"""Runtime shop cooldown reset and free-shop (0-gold/0-lumber) toggle for both editions."""
from war3_battle_controls import _context


def shop_status(api):
    empty = dict(enabled=False, items=0, units=0, shops=0)
    if getattr(api, 'offline', False):
        return empty
    if api._game_edition == 'legacy':
        session = api._legacy
        if not session or not session.connected:
            return empty
        saved = getattr(session, '_free_shops', None)
        if saved and saved.get('world') == session.data.get('world'):
            return dict(enabled=True, items=saved['items'], units=saved['units'], shops=saved['shops'])
        return empty
    trainer, current = _context(api)
    if not trainer or not current:
        return empty
    engine = getattr(trainer, '_engine24268', None)
    if engine is None or (trainer.pid, trainer.hwnd) != (engine.pid, engine.hwnd):
        return empty
    saved = engine.session.cache.get('fullclone_free_shops')
    if not saved:
        return empty
    if saved.get('epoch') != engine.session.epoch:
        engine.session.cache.pop('fullclone_free_shops', None)
        return empty
    return dict(enabled=True, items=saved['items'], units=saved['units'], shops=saved['shops'])


def toggle_free_shops(api, connection):
    trainer, current = _context(api)
    if not current or connection != current:
        raise ValueError('游戏连接已变化，请重新读取')
    if api._game_edition == 'legacy':
        session = api._legacy
        world = session.data['world']
        saved = getattr(session, '_free_shops', None)
        active = bool(saved and saved.get('world') == world)
        result = trainer.toggle_free_shops(not active, expected_world=world)
        session.update(result)
        if result['enabled']:
            session._free_shops = dict(
                world=result['world'],
                items=result['items'],
                units=result['units'],
                shops=result['shops'],
            )
        else:
            session._free_shops = None
        return dict(
            success=True,
            enabled=result['enabled'],
            items=result['items'],
            units=result['units'],
            shops=result['shops'],
            skipped=result.get('skipped', 0),
            message=result['message'],
        )
    from war3_fullclone_shop_protocol import run_shop_free_off, run_shop_free_on

    engine = trainer._engine_instance_24268()
    saved = engine.session.cache.get('fullclone_free_shops')
    if saved and saved.get('epoch') != engine.session.epoch:
        engine.session.cache.pop('fullclone_free_shops', None)
        saved = None
    if saved:
        try:
            res = run_shop_free_off(trainer, saved['records'], saved['epoch'])
        except ValueError as exc:
            if '地图已改变' in str(exc):
                engine.session.cache.pop('fullclone_free_shops', None)
                return dict(
                    success=True,
                    enabled=False,
                    items=0,
                    units=0,
                    shops=0,
                    skipped=0,
                    message='地图已切换，新地图已恢复默认价格',
                )
            raise
        engine.session.cache.pop('fullclone_free_shops', None)
        msg = f"已恢复商店原价：物品 {res['items_changed']} 项，可雇佣单位 {res['units_changed']} 项"
        if res['skipped']:
            msg += f"（跳过已变化记录 {res['skipped']} 项）"
        return dict(
            success=True,
            enabled=False,
            items=res['items_changed'],
            units=res['units_changed'],
            shops=res['shops_visited'],
            skipped=res['skipped'],
            message=msg,
        )
    res = run_shop_free_on(trainer)
    if not res['records']:
        raise RuntimeError('当前地图未找到可改为免费的商店物品或单位')
    engine.session.cache['fullclone_free_shops'] = dict(
        epoch=res['epoch'],
        records=res['records'],
        items=res['items_changed'],
        units=res['units_changed'],
        shops=res['shops_visited'],
    )
    msg = f"已开启商店免费（0 元购）：物品 {res['items_changed']} 项，可雇佣单位 {res['units_changed']} 项"
    if res['truncated']:
        msg += '（超出备份上限的条目已保留原价）'
    return dict(
        success=True,
        enabled=True,
        items=res['items_changed'],
        units=res['units_changed'],
        shops=res['shops_visited'],
        skipped=0,
        message=msg,
    )


def reset_shop_cooldowns(api, connection):
    trainer, current = _context(api)
    if not current or connection != current:
        raise ValueError('游戏连接已变化，请重新读取')
    if api._game_edition == 'legacy':
        session = api._legacy
        result = trainer.reset_shop_cooldowns(expected_world=session.data['world'])
        session.update(result)
        return dict(
            success=True,
            shops=result['shops'],
            slots=result['slots'],
            changed=result['changed'],
            message=result['message'],
        )
    from war3_fullclone_shop_protocol import run_shop_reset

    res = run_shop_reset(trainer, include_units=False)
    shops = res['shops_visited']
    slots = res['slots_visited']
    changed = res['slots_changed']
    msg = (
        f'已刷新 {shops} 座商店库存冷却（恢复 {changed} 项商品，共检查 {slots} 项）'
        if shops
        else '当前地图未找到可刷新的商店'
    )
    return dict(success=True, shops=shops, slots=slots, changed=changed, message=msg)
