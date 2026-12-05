"""PyQt6 desktop console for the host-side WeChat bot.

Lives outside `bot/` so the brain package stays free of GUI imports; the console
still reads stores from `bot.*` (personas, impressions, transcripts, policy).
Entry point: `python -m console`.
"""
