"""StudyLoop MHC - AI Study Partner & Library Spot Matcher with MHC Auth + Supabase."""
import json
import os
import streamlit as st
from supabase import create_client

st.set_page_config(page_title="StudyLoop MHC", page_icon="📚", layout="centered")

# Connect to Supabase
supabase = create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])

# ------------------------------------------------------------------
# 1. CONSTANTS & AI PROMPT
# ------------------------------------------------------------------
TAGS = [
    "Quiet focus", "Co-working", "Talk it out", "Accountability",
    "Short blocks", "Long blocks", "Library", "Online"
]

WHEN_OPTIONS = ["Any time", "Tue 4-6 pm", "Wed 7-9 pm", "Weekend"]

SYSTEM_PROMPT = f"""You help college students find study partners.
Read the student's message and reply with ONLY a JSON object, no other text:
{{"tags": [3 to 5 tags chosen ONLY from this list: {TAGS}],
  "summary": "one friendly sentence describing how this student likes to study"}}"""


# ------------------------------------------------------------------
# 2. THE "AI" STEP: text in -> study profile out
# ------------------------------------------------------------------
def profile_demo(text):
    """Keyword rules so the app works without any API key."""
    t = text.lower()
    rules = {
        "Quiet focus": ["quiet", "silent", "focus", "distract"],
        "Co-working": ["nearby", "together", "alongside", "same room"],
        "Talk it out": ["talk", "discuss", "explain", "bounce"],
        "Accountability": ["track", "accountab", "procrastinat", "motivat", "due"],
        "Short blocks": ["short", "pomodoro", "50", "25"],
        "Long blocks": ["long", "hours", "all day"],
        "Library": ["library", "williston"],
        "Online": ["online", "zoom", "remote"],
    }
    tags = [tag for tag, words in rules.items() if any(w in t for w in words)]
    tags = tags[:5] or ["Co-working", "Accountability"]
    summary = "You seem to work best with " + ", ".join(x.lower() for x in tags[:3]) + "."
    return {"tags": tags, "summary": summary}


def get_api_key():
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        return key
    try:
        return st.secrets["ANTHROPIC_API_KEY"]
    except Exception:
        return None


def profile_llm(text, api_key):
    """Real AI version. Needs: pip install anthropic"""
    import anthropic
    client = anthropic.Anthropic(api_key=api_key)
    reply = client.messages.create(
        model="claude-sonnet-4-5",
        max_tokens=300,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": text}],
    )
    data = json.loads(reply.content[0].text)
    data["tags"] = [t for t in data["tags"] if t in TAGS]
    return data


def build_profile(text):
    key = get_api_key()
    if key:
        try:
            return profile_llm(text, key), "AI"
        except Exception as e:
            st.warning(f"The AI step had a problem ({e}). Using demo mode instead.")
    return profile_demo(text), "demo"


# ------------------------------------------------------------------
# 3. THE MATCHING STEP: profile in -> ranked Supabase recommendations
# ------------------------------------------------------------------
def match_from_db(profile_tags, when, fmt, current_email):
    rows = supabase.table("profiles").select("*").neq("email", current_email).execute().data
    scored = []
    for c in rows:
        c_tags = c.get("tags") or []
        score = len(set(profile_tags) & set(c_tags))
        if when != "Any time" and c.get("when_slot") == when:
            score += 1
        if c.get("format") == fmt:
            score += 1
        scored.append((score, c))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [(s, c) for s, c in scored if s > 0][:3]


def recommend_library_spot(tags):
    if "Quiet focus" in tags or "Long blocks" in tags:
        return "Williston Library – 3rd Floor Quiet Reading Room"
    if "Talk it out" in tags:
        return "Williston Library – Collaborative Group Study Room"
    if "Online" in tags:
        return "Any private study carrel or dorm desk with headphones"
    return "Williston Library – Main Atrium or 2nd Floor Tables"


# ------------------------------------------------------------------
# 4. AUTHENTICATION (MHC EMAIL + 6-DIGIT CODE)
# ------------------------------------------------------------------
if "user_email" not in st.session_state:
    st.session_state.user_email = None
if "otp_sent" not in st.session_state:
    st.session_state.otp_sent = False

if st.session_state.user_email is None:
    st.title("StudyLoop MHC")
    st.caption("Sign in with your Mount Holyoke email to find study partners and library spots.")
    email_input = st.text_input("MHC Email", placeholder="you@mtholyoke.edu").strip().lower()

    if st.button("Send Verification Code", type="primary"):
        if not email_input.endswith("@mtholyoke.edu"):
            st.error("Please use a valid @mtholyoke.edu email address.")
        else:
            supabase.auth.sign_in_with_otp({"email": email_input})
            st.session_state.pending_email = email_input
            st.session_state.otp_sent = True
            st.success("One-time verification code sent! Check your MHC inbox.")

    if st.session_state.otp_sent:
        code_input = st.text_input("Enter the verification code from your email.")
        if st.button("Verify & Log In"):
            try:
                res = supabase.auth.verify_otp({
                    "email": st.session_state.pending_email,
                    "token": code_input.strip(),
                    "type": "email"
                })
                if res.user:
                    st.session_state.user_email = res.user.email
                    st.rerun()
            except Exception:
                st.error("Invalid or expired code. Please try again.")
    st.stop()

# ------------------------------------------------------------------
# 5. MAIN INTERFACE (LOGGED IN)
# ------------------------------------------------------------------
user_email = st.session_state.user_email

with st.sidebar:
    st.header("About")
    st.write("StudyLoop MHC helps Mohos find study partners and library spots that fit how they work.")
    st.caption(f"Signed in as: `{user_email}`")
    st.caption("Privacy: Your email stays hidden until both students accept a match.")

    if st.button("Log Out"):
        st.session_state.user_email = None
        st.rerun()

    st.divider()
    if st.button("Delete My Data", type="secondary"):
        supabase.table("profiles").delete().eq("email", user_email).execute()
        st.session_state.user_email = None
        st.success("Your profile has been deleted from the database.")
        st.rerun()

st.title("StudyLoop MHC")
st.caption("Find a study partner or library spot that fits how you work.")

needs = st.text_area(
    "What are you working on, and how do you like to study?",
    placeholder="Stats problem set due tomorrow. I need quiet, but with someone nearby to keep me on track.",
    height=120,
)

col1, col2 = st.columns(2)
when = col1.selectbox("When", WHEN_OPTIONS)
fmt = col2.radio("Format", ["In person", "Online"], horizontal=True)
save_to_pool = st.checkbox("Make my study profile visible to other verified MHC students", value=True)

if st.button("Find my match", type="primary", use_container_width=True):
    if not needs.strip():
        st.error("Tell me a little about what you need first.")
    else:
        with st.spinner("Building your study profile..."):
            profile, source = build_profile(needs)

        st.session_state["profile"] = profile
        st.session_state["source"] = source
        st.session_state["when"] = when
        st.session_state["fmt"] = fmt

        if save_to_pool:
            # Generate anonymous label from email prefix without exposing full address
            anon_label = f"MHC Student ({user_email[:3]}***)"
            supabase.table("profiles").upsert({
                "email": user_email,
                "display_name": anon_label,
                "kind": "person",
                "detail": needs.strip()[:120],
                "when_slot": when,
                "format": fmt,
                "tags": profile["tags"],
                "is_demo": False
            }).execute()

if "profile" in st.session_state:
    profile = st.session_state["profile"]
    st.divider()
    st.subheader("Your study profile")
    st.markdown("  ".join(f"`{t}`" for t in profile["tags"]))
    st.info(f"{profile['summary']}  \n**Suggested spot:** {recommend_library_spot(profile['tags'])}")
    st.caption(f"Profile built by: {st.session_state['source']} mode")

    st.subheader("Recommended for you")
    results = match_from_db(profile["tags"], st.session_state["when"], st.session_state["fmt"], user_email)
    if not results:
        st.write("No matches yet. Try selecting 'Any time' or describing your needs a bit more.")

    for i, (score, c) in enumerate(results):
        with st.container(border=True):
            left, right = st.columns([3, 1])
            label = "Great fit" if score >= 3 else "Good fit"
            left.markdown(f"**{c['display_name']}**  ·  {label}")
            left.caption(f"{c['detail']}  ·  {c['when_slot']} ({c['format']})")
            left.markdown("  ".join(f"`{t}`" for t in (c.get("tags") or [])))

            action = "Send Invite" if c["kind"] == "person" else "Join"
            if right.button(action, key=f"act_{i}", use_container_width=True):
                st.success(f"Preset invite sent to {c['display_name']}! Their @mtholyoke.edu email will unlock once accepted.")
            if right.button("Report", key=f"rep_{i}", use_container_width=True):
                st.warning("User flagged for review.")

    st.divider()
    st.subheader("After your session")
    focus = st.select_slider("How focused were you?", options=[1, 2, 3, 4, 5], value=4)
    feedback = st.text_input("Anything we should know? (optional)")
    if st.button("Submit check-in"):
        st.success(f"Thanks! You rated this session {focus}/5.")
