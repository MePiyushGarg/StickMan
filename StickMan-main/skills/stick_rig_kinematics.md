# Skill: Stick-Rig Kinematics & Color Isolation
- **Strict Color Isolation**: Arenas MUST stay desaturated matte grey/slate (`desaturate_arena >= 0.40`). Hero RIOT is pure neon yellow (`#FFE600`) with white core eyes/aura glow. Every rival uses one distinct vivid color or solid shadow-core with rim light so fighters NEVER blur into the background.
- **Silhouette Readability**: Distinct weapons (`katana`, `greatsword`, `scythe`, `twin_daggers`, `chain_whip`, `staff`, `gauntlets`) and head accessories (`clock_halo`, `crown`, `horns`, `hood`, `blindfold`, `mask`, `shards`) make opponents identifiable in 0.2 seconds.
- **Grounded Contact**: Feet anchor on `GROUND_Y` unless jumping, launched (`knockback`), or slammed (`crater_down`).
- **Evolving Hero**: As `story.json` level increases, RIOT's `aura_tier` intensifies (stronger outer glow, floating sparks, longer scarf physics, cleaner stance).
