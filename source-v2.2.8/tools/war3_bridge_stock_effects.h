/* Stock target abilities shared by both game editions. */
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
#define STANDARD_EFFECT_COUNT (sizeof(standard_buffs)/sizeof(standard_buffs[0]))
#define STOCK_SPELLCASTER 0x686d7072u /* The classic Priest has a native mana pool. */
#define STOCK_CASTER_LOCUST 0x416c6f63u /* Aloc keeps the transparent caster out of player selection. */
