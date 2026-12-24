# Skill: Beat-Sync Fight Choreography
- Structure every 40-52s Short in **4 tight beats**:
  1. **0-4s Cold Open Clash**: Instant collision on frame 1 (punch/slash/clash + B&W impact flash). Max 8 words, naming the rival weakness.
  2. **4-24s Escalating Fight**: Fast 1.5-2.5s exchanges. RIOT tries a previously unlocked move (from `story.json`) and gains hope around the midpoint.
  3. **24-36s Counter & Defeat**: Rival unleashes `signature_move`. RIOT gets knocked down hard (`crater_down` / `down`). Trigger `silence_drop: true` on the turning-point beat.
  4. **36-50s Realization & Skill Unlock**: Cut to `closeup_face` or `closeup_fist`. Deliver 1-2 stoic mentor lines explaining *why* RIOT lost and tie it directly to a real-life mindset shift. Flash `skill_card: true` and end with `rise_up` (loop-friendly back into fighting stance).
- Use `clash`, `combo_flurry`, `uppercut`, `roundhouse`, `beam_clash` on high-energy beats and `down`/`closeup_face` when music drops.
- Never exceed 1-3 words per subtitle burst. Keep sentences sharp, punchy, and rhythmic.
