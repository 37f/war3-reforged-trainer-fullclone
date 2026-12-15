/* Stock target abilities shared by both game editions. */
#ifndef WAR3_BRIDGE_STOCK_EFFECTS_H
#define WAR3_BRIDGE_STOCK_EFFECTS_H
typedef struct {uint32_t ability, buff, order;} StockEffect;
static const StockEffect standard_buffs[]={
    /* Stock creep variants apply the same buff and require no player tech. */
    {0x41436966u,0x42696e66u,852066}, /* ACif: Inner Fire */
    {0x4143626cu,0x42626c6fu,852101}, /* ACbl: Bloodlust */
    {0x4143616du,0x42616d73u,852186}, /* ACam: Anti-magic Shell */
};
static const StockEffect standard_debuffs[]={
    {0x41436373u,0x42637273u,852190}, /* ACcs: Curse */
    {0x41437377u,0x42736c6fu,852075}, /* ACsw: Slow */
    {0x41436666u,0x42666165u,852149}, /* ACff: Faerie Fire */
};
static const StockEffect battle_weaken_debuffs[]={
    {0x41436372u,0x42637269u,852189}, /* ACcr: Cripple */
    {0x41437377u,0x42736c6fu,852075}, /* ACsw: Slow */
    {0x41436373u,0x42637273u,852190}, /* ACcs: Curse */
    {0x41436666u,0x42666165u,852149}, /* ACff: Faerie Fire */
};
static const StockEffect battle_fortify_buffs[]={
    {0x4143626cu,0x42626c6fu,852101}, /* ACbl: Bloodlust */
    {0x4143726fu,0x42726f61u,852164}, /* ACro: Roar (immediate 500 AoE) */
    {0x41436966u,0x42696e66u,852066}, /* ACif: Inner Fire */
    {0x4149786bu,0x4262736bu,852100}, /* AIxk: Berserk (self-cast, checkDep=0 -> Bbsk) */
};
#define STANDARD_EFFECT_COUNT (sizeof(standard_buffs)/sizeof(standard_buffs[0]))
#define BATTLE_WEAKEN_COUNT (sizeof(battle_weaken_debuffs)/sizeof(battle_weaken_debuffs[0]))
#define BATTLE_FORTIFY_COUNT (sizeof(battle_fortify_buffs)/sizeof(battle_fortify_buffs[0]))
#define STOCK_ROAR_ABILITY 0x4143726fu /* ACro uses IssueImmediateOrderById on dummy caster. */
#define STOCK_BERSERK_ABILITY 0x4149786bu /* AIxk: self-cast Berserk (item variant, no Robk tech req). */
#define STOCK_BERSERK_FALLBACK 0x4162736bu /* Absk: Orc Troll Berserker fallback if AIxk unavailable. */
#define STOCK_SPELLCASTER 0x686d7072u /* The classic Priest has a native mana pool. */
#define STOCK_CASTER_LOCUST 0x416c6f63u /* Aloc keeps the transparent caster out of player selection. */
#define STOCK_PRIEST_HEAL 0x41686561u /* Ahea: strip auto-cast Heal from dummy Priest. */
#define STOCK_UNIT_ATTACK 0x4161746bu /* Aatk: strip auto-attack from dummy Priest. */
#endif
