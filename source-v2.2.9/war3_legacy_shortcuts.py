"""Keyboard chords for the connected classic game window."""
import ctypes
from ctypes import wintypes

from war3_artifact_plan import DEFAULT_ARTIFACT_CODES


VK_SHIFT = 0x10


# Keep the table in execution order. The UI reads this list from the desktop bridge.
SHORTCUTS = (
    ('replace', 'Ctrl+U+8', '替换单位', (ord('U'), ord('8')), True, False),
    ('revive_selected', 'Ctrl+F+H', '复活选中玩家阵亡英雄', (ord('F'), ord('H')), True, False),
    ('teleport', 'Ctrl+X', '瞬间移动', (ord('X'),), True, False),
    ('read', 'F5', '读取全部单位', (0x74,), False, False),
    ('fill_army', 'Ctrl+Space', '选中玩家全军生命魔法全满', (0x20,), True, False),
    ('level_up', 'Ctrl+Q', '增加一级', (ord('Q'),), True, False),
    ('attributes_up', 'Alt+Q', '永久三围各加2', (ord('Q'),), False, True),
    ('resources', 'Ctrl+L', '增加金币与木材', (ord('L'),), True, False),
    ('clone_self', 'Ctrl+A', '复制给自己', (ord('A'),), True, False),
    ('clone', 'Ctrl+B', '复制选中单位', (ord('B'),), True, False),
    ('mass_clone', 'Ctrl+N', '大量复制', (ord('N'),), True, False),
    ('reveal', 'Home', '全开视野', (0x24,), False, False),
    ('hide', 'End', '恢复战争迷雾', (0x23,), False, False),
    ('invulnerable', 'Ctrl+E', '无敌', (ord('E'),), True, False),
    ('vulnerable', 'Ctrl+R', '取消无敌', (ord('R'),), True, False),
    ('reset_cooldown', 'Ctrl+Z', '重置技能与商店冷却', (ord('Z'),), True, False),
    ('scale', 'Ctrl+P', '设置缩放', (ord('P'),), True, False),
    ('add_item', 'Ctrl+Y', '添加物品', (ord('Y'),), True, False),
    ('add_ability', 'Ctrl+G', '添加技能', (ord('G'),), True, False),
    ('toggle_control', 'Ctrl+I+O', '控制／恢复选中玩家', (ord('I'), ord('O')), True, False),
    ('duplicate_inventory', 'Ctrl+D', '复制背包物品', (ord('D'),), True, False),
    ('charges', 'Ctrl+F', '设置物品数量', (ord('F'),), True, False),
    ('ability_level', 'Ctrl+H', '设置技能等级', (ord('H'),), True, False),
    ('remove_ability', 'Ctrl+J', '移除技能', (ord('J'),), True, False),
    ('all_auras', 'Ctrl+Num1', '全光环', (0x61,), True, False),
    ('all_passives', 'Ctrl+Num2', '全被动', (0x62,), True, False),
    ('reinforce', 'Ctrl+Num4', '在鼠标处生成给自己', (0x64,), True, False),
    ('tech', 'Ctrl+Num6', '为自己解锁科技', (0x66,), True, False),
    ('transfer_owner', 'Ctrl+I+U', '把选中单位给指定玩家', (ord('I'), ord('U')), True, False),
    ('join_team', 'Ctrl+F1', '把选中玩家加入队伍', (0x70,), True, False),
    ('point_spell', 'Ctrl+F2', '释放鼠标位置技能', (0x71,), True, False),
    ('gather_items', 'Alt+F2', '聚集全图地面物品', (0x71,), False, True),
    ('gold_mine', 'Alt+Space', '设置金矿黄金', (0x20,), False, True),
    ('read_native', 'Ctrl+F11', '读取所有选中单位', (0x7a,), True, False),
    ('kill_unit', 'Ctrl+Shift+K', '秒杀选中单位', (VK_SHIFT, ord('K')), True, False),
    ('explode', 'Ctrl+W', '瞬间爆炸目标单位', (ord('W'),), True, False),
    ('drop_inventory', 'Ctrl+T', '丢弃背包所有物品', (ord('T'),), True, False),
    ('share_control', 'Ctrl+I', '获取对方控制权', (ord('I'),), True, False),
    ('artifact_pack', 'Ctrl+Num3', '得到6个神器', (0x63,), True, False),
    ('call_reinforcements', 'Ctrl+K', '呼叫增援', (ord('K'),), True, False),
    ('preset_item', 'Ctrl+M', '得到物品', (ord('M'),), True, False),
    ('preset_tech', 'Ctrl+O', '得到科技', (ord('O'),), True, False),
    ('collision_off', 'Alt+L', '无视碰撞体积', (ord('L'),), False, True),
    ('kill_owner', 'Alt+E', '秒杀玩家的所有单位', (ord('E'),), False, True),
    ('add_skill_point', 'Alt+W', '增加技能点数', (ord('W'),), False, True),
    ('xp_rate', 'Alt+R', '增加经验获取率', (ord('R'),), False, True),
    ('pause_unit_mode', 'Alt+F', '暂停/恢复单位', (ord('F'),), False, True),
    ('pause_game_mode', 'Alt+G', '暂停/恢复游戏', (ord('G'),), False, True),
    ('end_game', 'Alt+H', '结束游戏', (ord('H'),), False, True),
    ('reset_ability', 'Alt+T', '重置指定技能冷却', (ord('T'),), False, True),
    ('allied_cooldowns', 'Alt+C', '重置本方全部技能冷却', (ord('C'),), False, True),
    ('create_all_items', 'Ctrl+S', '创建原版目录全部物品', (ord('S'),), True, False),
    ('all_debuffs', 'Alt+Y', '施加常用负面效果', (ord('Y'),), False, True),
    ('all_buffs', 'Alt+U', '施加常用强化效果', (ord('U'),), False, True),
    ('remove_all_abilities', 'Alt+J', '删除原版英雄技能', (ord('J'),), False, True),
    ('ally_health_lock', 'Alt+K', '本方定时补满生命', (ord('K'),), False, True),
    ('rapid_build', 'Alt+V', '持续快速建造/升级', (ord('V'),), False, True),
    ('instant_victory', 'Alt+B', '直接胜利', (ord('B'),), False, True),
    ('game_speed', 'Alt+N', '加速/恢复游戏', (ord('N'),), False, True),
    ('fullscreen_swarm', 'Alt+I', '全屏腐臭蜂群', (ord('I'),), False, True),
    ('fullscreen_clap', 'Alt+O', '全屏雷霆一击', (ord('O'),), False, True),
    ('fullscreen_monsoon', 'Alt+P', '全屏季风', (ord('P'),), False, True),
    ('fullscreen_starfall', 'Alt+A', '全屏群星陨落', (ord('A'),), False, True),
    ('fullscreen_forked', 'Alt+S', '全屏叉状闪电', (ord('S'),), False, True),
    ('fullscreen_auto', 'Alt+D', '全屏自动特效攻击', (ord('D'),), False, True),
)

SHORTCUT_GROUPS = {
    'heroes': ('level_up','attributes_up','add_skill_point','xp_rate'),
    'units': ('read','read_native','teleport','kill_unit','explode','fill_army','clone_self','clone','mass_clone',
              'replace','invulnerable','vulnerable','scale','collision_off','kill_owner','pause_unit_mode',
              'revive_selected','reinforce','call_reinforcements','ally_health_lock'),
    'teams': ('share_control','toggle_control','transfer_owner','join_team'),
    'skills': ('reset_cooldown','add_ability','ability_level','remove_ability','all_auras','all_passives','point_spell',
               'reset_ability','allied_cooldowns','all_buffs','all_debuffs','remove_all_abilities'),
    'items': ('add_item','preset_item','duplicate_inventory','drop_inventory','charges','artifact_pack','gather_items','create_all_items'),
    'resources': ('resources','gold_mine','tech','preset_tech','rapid_build'),
    'world': ('reveal','hide','pause_game_mode','end_game','instant_victory','game_speed'),
    'fullscreen': ('fullscreen_swarm','fullscreen_clap','fullscreen_monsoon','fullscreen_starfall','fullscreen_forked','fullscreen_auto'),
}
DANGEROUS_SHORTCUTS = frozenset(('kill_unit','explode','drop_inventory','kill_owner','end_game','create_all_items',
                                 'remove_all_abilities','instant_victory'))
MOUSE_SHORTCUTS = frozenset(('teleport','clone_self','clone','mass_clone','reinforce','call_reinforcements',
                            'revive_selected','point_spell','gather_items','create_all_items'))

DEFAULT_OPTIONS = dict(count='1', ownerEnabled='0', owner='self', player='', formation='source', gap='128', rawcode='zhyd',
                       itemId='ckng', abilityId='AOsh', technologyId='Rost', armyScope='all', freezeBuildings='0',
                       scale='1.0', level='1', strength='', agility='', intelligence='',
                       customLevel='0', customAttributes='0', skillLevel='1', charges='1',
                       transferPlayer='', controlPlayer='', teamTarget='', color='0', techLevel='1', xpRate='1.0',
                       mineAmount='100000', pointSpell='AUin', gatherMode='all', gatherIds='',
                       supplySlot='1', supplyTarget='hero',
                       supply_name_1='恢复用品', supply_name_2='回城用品', supply_name_3='测试装备',
                       supply_text_1='', supply_text_2='', supply_text_3='', pauseUnit='pause', pauseGame='pause',
                       resetAbilityId='Apxf', skillPoints='1',
                       gameSpeed='2', fullscreenCount='5',
                       **{f'artifact{i}':code for i,code in enumerate(DEFAULT_ARTIFACT_CODES,1)})
TRIGGER_KEYS = frozenset(key for _, _, _, keys, _, _ in SHORTCUTS for key in keys if key != VK_SHIFT)


def shortcut_rows(disabled, *, active=()):
    groups = {action: category for category, actions in SHORTCUT_GROUPS.items() for action in actions}
    return [dict(id=action, keys=keys, label=label, category=groups[action], available=True, active=action in active,
                 enabled=action not in disabled, danger=action in DANGEROUS_SHORTCUTS, mouse=action in MOUSE_SHORTCUTS)
            for action,keys,label,*_ in SHORTCUTS]


def spawn_action(rawcode, options):
    if options['ownerEnabled'] == '1':
        return 'spawn_unit', {'rawcode': rawcode, 'owner': options['owner'], 'playerKey': options['player']}
    return 'reinforce', {'rawcode': rawcode}


def action_params(action, options):
    # Stored input is text, just like button input. Session/backend validation is shared.
    if action == 'level_up' and options['customLevel'] == '1':
        return 'level', {'value': options['level']}
    if action == 'attributes_up' and options['customAttributes'] == '1':
        return 'attributes', {key: options[key] for key in ('strength', 'agility', 'intelligence')}
    if action == 'fill_army':
        return action, {'scope': options['armyScope']}
    if action == 'scale':
        return action, {'value': options['scale']}
    if action == 'add_item':
        return action, {'rawcode': options['itemId'].strip()}
    if action == 'preset_item':
        return action, {'rawcode': options['itemId'].strip()}
    if action == 'artifact_pack':
        codes = tuple(options[f'artifact{i}'].strip() for i in range(1,7))
        if any(len(code)!=4 or not code.isascii() or not code.isalnum() for code in codes):
            raise ValueError('请输入区分大小写的 4 位 ASCII 字母或数字 ID。')
        return 'supply_pack', {'value':'hero', 'text':'\n'.join(f'{code} 1' for code in codes)}
    if action == 'add_ability':
        return action, {'rawcode': options['abilityId'].strip(), 'value': options['skillLevel']}
    if action == 'remove_ability':
        return action, {'rawcode': options['abilityId'].strip()}
    if action == 'ability_level':
        return action, {'rawcode': options['abilityId'].strip(), 'value': options['skillLevel']}
    if action == 'reset_ability':
        return action, {'rawcode': options['resetAbilityId'].strip()}
    if action == 'add_skill_point':
        return action, {'value': options['skillPoints']}
    if action == 'charges':
        return action, {'value': options['charges']}
    if action == 'call_reinforcements':
        return spawn_action(options['rawcode'].strip(), options)
    if action == 'reinforce':
        return 'reinforce', {'rawcode': options['rawcode'].strip()}
    if action in ('tech', 'preset_tech'):
        return 'tech', {'rawcode': options['technologyId'].strip()}
    if action == 'xp_rate':
        return action, {'value': options['xpRate']}
    if action == 'game_speed':
        return action, {'value': options['gameSpeed']}
    if action == 'fullscreen_auto':
        return action, {'value': options['fullscreenCount']}
    if action == 'share_control':
        return 'toggle_control', {}
    if action in ('pause_unit_mode', 'pause_game_mode'):
        key, subject = ('pauseUnit','unit') if action=='pause_unit_mode' else ('pauseGame','game')
        mode = options[key]
        if mode not in ('pause','resume'):
            raise ValueError('经典版快捷键参数无效')
        return f'{mode}_{subject}', {}
    if action == 'transfer_owner':
        return action, {'playerKey': options['transferPlayer']}
    if action == 'join_team':
        return action, {'team': options['teamTarget']}
    if action == 'point_spell':
        return action, {'rawcode': options['pointSpell']}
    if action == 'gather_items':
        return action, {'value': options['gatherMode'], 'codes': options['gatherIds']}
    if action == 'gold_mine':
        return action, {'value': options['mineAmount']}
    return action, {}


class ShortcutInput:
    def __init__(self):
        self.reset()

    def reset(self):
        self.armed = False
        self.pending = None

    def sample(self, *, foreground, down):
        if not foreground:
            self.reset()
            return None
        active = {key for key in TRIGGER_KEYS if down(key)}
        modifiers = (down(0x11), down(0x12), down(VK_SHIFT))
        blocked = down(0x5B) or down(0x5C)
        if not active:
            self.armed = True
            pending, self.pending = self.pending, None
            return pending[0] if pending and pending[1] == modifiers and not blocked else None
        if not self.armed or blocked:
            self.reset()
            return None
        # A shorter binding that is also a chord prefix fires on release. The
        # full chord consumes both keys, in either order, before a short action.
        matched, prefix = None, False
        for action, _, _, keys, ctrl, alt in SHORTCUTS:
            if modifiers != (ctrl, alt, VK_SHIFT in keys):
                continue
            # Shift must already be held as a modifier when the action key is pressed.
            triggers = set(keys) - {VK_SHIFT}
            if active == triggers:
                matched = action
            elif active < triggers:
                prefix = True
        self.armed = prefix
        self.pending = (matched, modifiers) if matched and prefix else None
        if not prefix:
            return matched
        return None


class ClassicWindowKeys:
    def __init__(self):
        self.user32 = ctypes.WinDLL('user32', use_last_error=True)
        self.user32.GetForegroundWindow.restype = wintypes.HWND
        self.user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
        self.user32.GetAsyncKeyState.restype = ctypes.c_short

    def is_foreground(self, hwnd):
        return bool(hwnd and self.user32.GetForegroundWindow() == hwnd)

    def down(self, key):
        return bool(self.user32.GetAsyncKeyState(key) & 0x8000)
