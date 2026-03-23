"""Tek satırlık boşlukla ayrılmış kelime bulutunu keywords.csv için satırlara böler."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Kullanıcının yapıştırdığı tam metin (tek satır, tabloda hücreler boşlukla birleşmiş)
BLOB = """
feedback accurate feedback false hope marked as correct mispronounce pronunciation speak correctly AI voice silent letters grammar rules misunderstands glorified flashcard speech recognition lenient overly lenient wrong correction error detection feedback depth fluency check pronunciation feedback AI assessment voice accuracy repeats herself no variety scripted conversation not detailed enough subtle errors no feedback automatically always follows random plan topic unpredictable inaccurate wrong answer score incorrect marks wrong AI mistake feedback easy to miss feedback hard to find instant correction real-time correction correction feels natural no grammar explanation lacks depth brief feedback actionable feedback helpful correction corrects my mistakes transcribe wrong language conversation flow buggy doesn't register speech not recognized broken fix sentence delete sentence glitch drops mistakes kanji for Chinese speaks wrong language crash when minimised won't even open stopped working app crashes connection issues freezes doesn't save progress tutor did not show up no connection video glitched slides freeze messages not loading lag unresponsive cuts off stutters recognition error disconnects technical issue natural conversation flow conversation feels forced feels like interrogation one-sided conversation shallow conversation repetitive exercises too repetitive lack of variety no offline mode offline access tutor real people AI to chat with native speaker demonic voice creepy voice ChatGPT fish not nets AI answer introverted scared to speak feels natural robotic human-like real conversation like a real person replace a live tutor scripted animated role-play sticks to a script speaking anxiety biometric data AI mining operation practice without fear no judgment natural unnatural authentic feels robotic like a bot human feedback personal tutor tutor no show tutor canceled tutor didn't show up no consequence for tutor tutor unprepared tutor indifferent tutor blocked me tutor quality varies not certified no teaching qualification native speaker advantage real person human connection personal relationship tutor friendliness tutor patience great tutor amazing teacher tutor didn't prepare unqualified tutor poorly speaking English tutor inconsistent tutor tutor attitude low pressure environment speaking confidence uncanny valley 3D avatar animated avatar avatar distracting AI feels like a person AI character personality no fear of judgment practice without pressure relaxed environment beginner existing knowledge level overwhelming unnecessary words skip mismatch first principles too advanced A1 A2 incremental proficiency course structure repetitive higher levels repetitive little integration one-size-fits-all hyper-personalization tailored learning structured plan progress tracking adaptive personalized learning path goal-focused lessons learning plan doesn't work always random doesn't adapt customized tailored difficulty too easy too hard my level curriculum progression tutor adapts to my level lesson style structured lesson no curriculum unstructured informal lesson casual conversation practice flexible schedule lesson recording homework tutor matches learning style goal-focused tutor didn't follow plan no lesson plan surface answers not organized on time rigid learning path learning path resets no spaced repetition no vocabulary tracking bite-sized lessons well-paced too simple real-world context artificial phrases strange example sentences not enough levels content depth shallow features limited content actually improved saw progress felt improvement streak energy hearts league leaderboard motivated daily streak obsessive compulsive quit dread cap energy system cash grab greedy punished for using the app locked out energy depletes perfect lesson drains energy waiting for recharge 18 hours habit loop trust loop drives people away user anxiety calculating energy costs robotic answer machines XP points collectibles reward badge daily goal addictive give up lost motivation boring engagement keep going fun to use enjoyable engaging no longer fun feels like a game too gamified excessive gamification intrinsic motivation extrinsic reward competitive keeps me engaged stopped using uninstalled deleted the app came back to interface layout navigation touch one hand snappy primitive notification open beta airpods calendar full access no back button badly designed very repetitive silly screens doesn't explain copy-paste emails closing tickets support team is rubbish hard to reach support confusing platform lesson management terrible built-in navigation missing chat box won't go away images won't send slow loading simply never loads UX UI usability design accessible responsive dark mode login sync button scroll video call quality screen sharing virtual classroom classroom freezes enter classroom button scheduling conflict rescheduling booking system calendar sync availability on-demand instant access connection dropped video quality poor audio issues whiteboard screen share blurry app not optimized mobile app buggy no centralized system intuitive not intuitive easy to use hard to use user-friendly cluttered confusing interface easy to navigate hard to navigate clean design polished well-organized disorganized seamless friction learning curve confusing copy vague explanations unclear instructions onboarding restricted navigation can't jump between lessons linear path no search function notification overload push notification permission prompt too many options minimal design outdated design visually appealing touch-friendly smooth laggy premium subscription free trial refund cancel auto renew expired deducted tricks customer service minutes lost money back upsell charged $250 shady sign up misleading pricing no refund cancellation fee false advertising not willing to refund annual subscription cannot be canceled unauthorized debit account deactivated without notice subscription increases pressure to pay ad-heavy unskippable ads restricted free learning convert to paid dark patterns dark UX paywall free tier in-app purchase billing scam hidden fee worth it overpriced value for money cancel anytime unused lessons expired lessons disappeared paid for lessons not used minutes don't roll over unused minutes lost strict refund policy no cash refund commission too high trial lesson not paid 100% satisfaction guarantee charged for missed lesson account deactivated with money subscription downgrade failed funds frozen blocked account money not refunded subscription renewed higher no way to cancel expiring minutes per minute billing confusing subscription tiers unclear pricing misleading trial charged without notice shady sign-up process transparent pricing no hidden costs good value not worth the money too expensive fairly priced free version enough free version too limited forced to subscribe upsell every lesson great tutor bad platform tutor good app bad platform disappointing service good app not despite bad app tutor makes up for it platform lets me down tutor accountability no consequence for cancellation tutor loyalty favorite tutor banned tutor deactivated lost my teacher teacher disappeared tutor consistency same tutor every week tutor relationship personal connection real human interaction human touch authentic interaction native speaker quality cultural context accent practice natural speech patterns conversational fluency idioms from native real world English
""".strip()


def tokenize(s: str) -> list[str]:
    """Boşlukla ayrılmış tokenlar; $250, 100%, don't gibi parçalar tek token."""
    s = re.sub(r"\s+", " ", s.strip())
    if not s:
        return []
    return s.split(" ")


def main() -> None:
    out = ROOT / "keywords.csv"
    toks = tokenize(BLOB)
    seen: set[str] = set()
    rows: list[str] = []
    for t in toks:
        t = t.strip()
        if not t:
            continue
        key = t.lower()
        if key in seen:
            continue
        seen.add(key)
        rows.append(t)

    lines = ["keyword"] + rows
    out.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    print(f"Wrote {len(rows)} unique tokens -> {out}")


if __name__ == "__main__":
    main()
