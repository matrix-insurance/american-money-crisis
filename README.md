# American Money Crisis: automatic video pipeline

Har video Gemini (research + script), edge-tts (American awaaz), Pixabay (free clips), FRED (asli US data charts) aur FFmpeg se banti hai, phir Zernio ke zariye YouTube par **PRIVATE** upload hoti hai. Aap check karke Public karte hain. Is mein Claude ke credits nahi lagte.

## Kaise chalta hai
- Khud: har Mon, Wed, Fri subah 9 baje (Pakistan time) `topics.csv` ka agla `pending` topic.
- Manual: GitHub > Actions > **Make video** > Run workflow (topic khali chhorein ya apna likh dein).

## Review
- `output/<date>-<topic>/REVIEW.md`: script, title, description, YouTube private link
- `research.md`: facts aur sources (numbers yahan se check karein)
- Video download: Actions run > Artifacts > `video` (14 din)

## Secrets (Settings > Secrets and variables > Actions)
`GEMINI_API_KEY`, `PIXABAY_API_KEY`, `FRED_API_KEY`, `ZERNIO_API_KEY`

Optional variables: `VOICE` (default `en-US-AndrewMultilingualNeural`), `GEMINI_MODEL`, `ZERNIO_YOUTUBE_ACCOUNT_ID`.

## Music
`assets/music/` mein YouTube Audio Library se download ki hui background music (.mp3) daal dein. Pipeline har video mein halki awaaz mein ek track laga degi.

## Topics
`topics.csv` mein naye rows `pending` status ke saath add karein.
