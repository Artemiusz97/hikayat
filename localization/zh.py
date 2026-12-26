# Chinese Mandarin (zh) mechanics dictionary for Hikayat

ITEM_ICON_KEYWORDS = {
    # 0. Digital Media Items
    "digital_video": ("视频", "录像", "片段"),
    "digital_photo": ("照片", "相片", "自拍"),

    # 1. Accessories
    "accessories": ("戒指", "指环", "手镯", "手链"),
    "amulet": ("项链", "护身符", "吊坠", "法珠", "符咒"),

    # 2. Weapons & Tools
    "phone": ("手机", "智能手机"),
    "backpack": ("背包", "行囊", "布袋", "包裹"),
    "wand": ("法杖", "魔杖", "权杖"),
    "grimoire": ("法术书", "秘典", "魔导书", "古卷", "经卷"),
    "bow": ("长弓", "短弓", "弓", "弩", "十字弩"),
    "gun": ("火枪", "手枪", "步枪", "猎枪"),
    "dagger": ("匕首", "短刀", "短剑", "飞刀", "马来短剑", "短怀剑"),
    "axe": ("战斧", "斧", "板斧", "手斧"),
    "hammer": ("战锤", "铁锤", "大锤", "重锤"),
    "spear": ("长枪", "长矛", "战戟", "三叉戟", "标枪"),
    "whip": ("长鞭", "皮鞭", "锁链"),
    "sword": ("长剑", "铁剑", "宝剑", "短剑", "巨剑", "大剑", "太刀", "弯刀", "剑"),

    # 3. Clothing / Armor / Headwear
    "crown": ("王冠", "皇冠", "头冠", "冕"),
    "glasses": ("眼镜", "目镜"),
    "top_hat": ("礼帽", "高顶礼帽"),
    "helm": ("头盔", "面具", "兜帽", "战盔"),
    "cap": ("便帽", "帽子"),
    "boots": ("长靴", "战靴", "皮靴", "鞋", "靴子", "凉鞋"),
    "gloves": ("手套", "护手", "铁手套", "臂铠"),
    "pants": ("裤子", "长裤", "护腿", "裙"),
    "armor": (
        "板甲", "盔甲", "锁子甲", "战甲", "长袍", "法袍", "外衣", "胸甲", "皮甲", "大衣", "制服", "衬衫", "和服", "羽织", "卡巴雅", "宋吉锦"
    ),
    "shield": ("盾牌", "圆盾", "大盾", "重盾", "盾"),
    "facewear": ("面饰", "眼镜", "护目镜", "单片眼镜", "面甲", "面罩", "面具", "呼吸面罩"),
    "outerwear": (
        "外套", "外衣", "夹克", "西装外套", "大衣", "风衣", "开衫",
        "连帽衫", "背心", "披风", "斗篷", "燕尾服"
    ),
    "bra": ("胸罩", "文胸", "内衣套装"),
    "underwear": ("内裤", "平角裤", "三角裤", "丁字裤", "贴身内衣"),

    # 4. Slot Type Fallbacks
    "slot_main_weapon": ("主手武器", "主武器"),
    "slot_off_hand_weapon": ("副手武器", "副武器"),
    "slot_weapon": ("武器",),
    "slot_shield": ("盾牌",),
    "slot_head": ("头部", "头盔"),
    "slot_face": ("面部", "面饰", "眼镜", "面具"),
    "slot_outer_top": ("外层上装", "外套", "外衣"),
    "slot_inner_top": ("内层上装", "上衣", "内搭"),
    "slot_bottom": ("下装", "裤子"),
    "slot_gloves": ("手套",),
    "slot_shoes": ("鞋子",),
    "slot_top": ("上装",),
    "slot_armor": ("护甲", "盔甲"),
    "slot_bra": ("胸罩", "文胸"),
    "slot_underwear": ("内裤", "贴身内衣"),

    # 5. Consumables & Quest Items
    "boba": ("奶茶", "珍珠奶茶"),
    "coffee": ("咖啡",),
    "tea": ("茶", "绿茶", "红茶"),
    "wine": ("葡萄酒", "红酒"),
    "beer": ("啤酒", "麦酒"),
    "drink": ("饮料", "清水", "泉水"),
    "food": ("食物", "干粮", "面包", "肉"),
    "health": ("治疗", "生命", "绷带", "金创药", "伤药"),
    "mana": ("法力", "魔力", "法力药水"),
    "potion": ("药水", "药剂", "秘药", "灵药", "疯柑", "净盐", "线香", "黄瓜", "油豆腐", "符箓", "寒铁护符"),
    "quest": ("钥匙", "地图", "密信", "卷轴", "信件", "古籍", "信函", "狐火铜铃", "竹笛", "传世圣物", "铃铛", "suzu", "serunai", "pusaka"),
}

TWO_HANDED_ARCHETYPES = (
    "双手剑", "巨剑", "大剑", "战戟", "长矛", "长柄斧", "pollaxe", "长弓", "十字弩", "重火枪"
)

TWO_HANDED_KEYWORDS = (
    "双手", "巨剑", "大剑", "双手剑", "战戟", "长柄斧", "pollaxe", "长弓", "弩"
)

ITEM_LEMMAS = {
    "weapons": [
        "剑", "长剑", "铁剑", "宝剑", "短刀", "匕首", "战斧", "长枪", "长矛", "战锤", "长弓", "弩", "法杖", "火枪"
    ],
    "shields": [
        "盾", "盾牌", "圆盾", "重盾"
    ],
    "head": [
        "头盔", "战盔", "兜帽", "面具", "王冠"
    ],
    "armor": [
        "盔甲", "板甲", "锁子甲", "胸甲", "长袍", "战甲", "皮甲"
    ],
    "pants": [
        "裤子", "长裤", "护腿"
    ],
    "gloves": [
        "手套", "护手", "臂铠"
    ],
    "shoes": [
        "战靴", "长靴", "皮靴", "鞋子"
    ],
    "accessories": [
        "戒指", "护身符", "项链", "手镯", "法珠"
    ],
    "usables": [
        "药水", "治疗药水", "法力药水", "干粮", "面包", "肉", "茶", "水", "酒"
    ],
    "tomes_and_quests": [
        "卷轴", "秘典", "古卷", "钥匙", "地图", "信件", "密信"
    ],
}

ENEMY_AFFIXES = {
    "Volatile": "易爆",
    "Overclocked": "超频",
    "Vampiric": "吸血",
    "Phasing": "相位",
    "Corrosive": "腐蚀",
    "Grounded": "绝缘",
    "Hydro-Shielded": "水盾",
    "Tempest-Wreathed": "风暴缠绕",
}

REVERSE_ENEMY_AFFIXES = {v.lower(): k for k, v in ENEMY_AFFIXES.items()}

DIALOGUE_EXIT_PHRASES = (
    "道别并离开", "离开交谈", "告辞", "告别", "结束对话", "转身离开", "离去", "退下", "就此别过"
)

DIALOGUE_INIT_PREFIXES = (
    "与同伴交谈：",
    "上前交谈", "走近交谈", "打招呼", "询问", "走近并交谈", "商讨", "拜访", "搭话"
)

SPEAK_WITH_COMPANION_TEMPLATE = "与同伴交谈：{name}"

MOVEMENT_PREFIXES = (
    "前往", "去往", "走进", "进入", "动身前往", "返回", "穿过", "深入", "下到"
)


FOLKLORE_SANCTUARY_LABELS = {
    "kitsune_spirit_merchant": "稻荷灵药铺",
    "bunian_pusaka_merchant": "传世圣物匠师馆",
    "ranger_station_outfitter": "林区护林补给商",
    "spirit_relay_badge": "灵脉传讯",
    "veil_unattuned_badge": "凡俗门径",
    "veil_attuned_badge": "灵障已共鸣",
    "twilight_veil_badge": "逢魔时刻·灵障渐薄",
    "leyline_passage_badge": "灵脉秘径",
    "sanctuary_pact_warning": "已违背灵境互不侵犯盟约——请于外门奉上 100 金币赎罪供奉。",
}


QUEST_UI_LABELS = {
    "quest_travel_to": "前往{dest}",
    "quest_wrap_up_and_head_to": "结束与{npc}的交谈，前往{dest}",
    "chapter_bridge_advance_choice": "追查浮现的新线索",
    "chapter_bridge_advance_with_teaser": "追查线索：{teaser}",
    "chapter_bridge_debrief_choice": "与{npc}复盘刚才发生的事",
    "prologue_horizon_default": "揭开城门之外悄然涌动的异样波澜。",
    "bounty_board_locked_prologue": "完成序章即可解锁悬赏板。",
    "heat_label": "热度",
    "heat_tooltip_watchful": "戒备 — 流言与目光开始停留更久。",
    "heat_tooltip_tightened": "收紧 — 巡逻、盘查与社交阻力上升。",
    "heat_tooltip_peak": "顶峰 — 对手已准备反击。",
    "turn_in_objective_prefix": "交付",
    "return_to_client": "返回{client}处",
}

ANOMALOUS_SITE_UI_LABELS = {
    "unreconnoitered_badge": "[未勘查 —— {grade}级]",
    "unreconnoitered_summary": "进入此隔离区以勘查其领域规则、元素属性与稳定锚点。",
    "milestone_10_title": "外围封锁区收复（10处站点）",
    "milestone_10_reward": "+15 阵营晋升声望与 +250G 危险津贴",
    "milestone_22_title": "都市灵网稳态化（22处站点）",
    "milestone_22_reward": "野外谐振器升级（每日 4 次充能）",
    "milestone_36_title": "都市守护者勋章（36/36 站点）",
    "milestone_36_reward": "+30 声望、每日 5 次充能与守护者以太精密时计圣遗物"
}

STATURE_LABELS = {
    "miniature": "娇小迷你",
    "short": "矮小",
    "below_average": "偏矮",
    "average": "中等",
    "tall": "高挑",
    "towering": "魁梧高大",
}

PHYSIQUE_LABELS = {
    "slim": "纤瘦",
    "average": "匀称",
    "athletic": "健美",
    "muscular": "魁梧健硕",
    "voluptuous": "丰满妖娆",
    "stocky": "结实敦厚",
    "chubby": "圆润丰腴",
}

ASSET_TEXTURE_LABELS = {
    "perky": "挺翘",
    "firm": "紧实",
    "supple": "柔韧",
    "teardrop": "水滴型",
    "plush": "丰软",
    "pillowy": "绵软",
    "bouncy": "弹润",
    "delicate": "娇嫩",
    "sensitive": "敏感",
    "veined": "青筋分明",
    "smooth": "光洁",
    "thick": "粗壮",
    "heavy": "沉实",
    "curved": "微弯",
    "tapered": "修长渐细",
}

SPECIES_SURFACE_LABELS = {
    "furred": "柔软绒毛",
    "scaled": "温润细鳞",
    "feathered": "丝绒羽绒",
    "aquatic": "水润光泽肌",
    "fever_warm": "炽热肌肤",
    "porcelain_silky": "瓷滑丝肌",
    "bio_synthetic": "仿生肌肤",
}

REAR_SIZE_LABELS = {
    "flat": "平坦",
    "small": "小巧紧致",
    "average": "匀称挺翘",
    "large": "丰满圆润",
    "huge": "饱满傲人",
}

REAR_TEXTURE_LABELS = {
    "firm": "紧实",
    "taut": "紧致",
    "supple": "柔韧",
    "rounded": "圆润",
    "plush": "丰软",
    "jiggly": "弹软",
}

BODY_PREFERENCE_LABELS = {
    "smaller_bb": "偏小胸部",
    "bigger_bb": "丰满胸部",
    "smaller_ass": "小巧臀部",
    "bigger_ass": "丰翘臀部",
    "taller_partner": "更高挑的伴侣",
    "shorter_partner": "更娇小的伴侣",
}

SPIRIT_COURT_LABELS = {
    "badge_human_world": "🏙️ 现世人间",
    "badge_veiled_realm": "⛩️ 隐雾灵界",
    "sworn_ally_active_header": "誓约盟友 — 九十声望宫廷契约",
    "sworn_ally_summon_ready": "三回合战斗召唤已激活",
    "sworn_ally_stat_bonus": "被动属性灵气",
    "autonomous_spirit_court_badge": "自治灵族宫廷",
    "spirit_court_non_joinable_note": "独立灵族宫廷 — 通过善举、比武切磋与宫廷委托赢取声望。",
    "ghoul_track_dark_crime": "暗黑秘行（快速升望）",
    "ghoul_track_grey_neutral": "灰白中立（无跨族波及）",
    "spirit_relay_neon_static_note": "⚡ 霓虹静电灵脉暴走：灵讯中继信号夹杂星界静电杂音。",
    "spirit_relay_ghoul_channel": "🦴 骨堂灵波中继已连通",
    "pale_wake_toll_waived": "🕯️ 苍白守夜祭 — 骨堂入城税暂免",
    "lantern_tide_ferry_waived": "🏮 千灯漂流潮 — 渡口摆渡费暂免",
    "event_crisis_commission_badge": "紧急灵界危机",
}

EXCITEMENT_STATUS_LABELS = {
    "warming_up": "渐入佳境",
    "arousal_building": "情欲渐起",
    "sensual_warmth": "旖旎温存",
    "deepening_pleasure": "欢愉渐深",
    "maintaining_rhythm": "稳步律动",
    "on_the_brink": "濒临顶点",
    "climax_reached": "到达高潮！",
    "climaxed_spent": "高潮余韵（力竭）",
    "climaxed_hypersensitive": "高潮余韵（极度敏感）",
    "aftershocks": "余韵轻颤",
    "turned_off_recoiling": "兴致受挫 / 退缩",
    "cooling_down": "余温消退",
    "cooled_down": "已平复",
    "lingering_heat": "余热未消",
    "catching_breath": "喘息平复",
    "watching_with_arousal": "动情注视",
    "band_simmering": "微热萌动",
    "band_flushed": "双颊泛红",
    "band_breathless": "气息急促",
    "band_on_the_brink": "濒临顶点",
    "band_peak": "巅峰绽放",
}

ROOM_ANCHOR_LABELS = {
    "focal_point_label": "当前位置",
    "talking_with": "正在与{names}交谈",
    "anchored_npcs": "附近人物",
    "here": "此处",
    "threshold_barrier": "上锁通道",
    "ephemeral_spot": "临时位置",
    "action_move": "移动到此",
    "action_search": "搜查",
    "action_cover": "掩护",
    "action_step_out": "走出掩护",
    "action_prefill": "填入草稿",
    "move_to_prop": "移动到 {prop}",
    "search_prop": "搜查 {prop}",
    "take_cover_prop": "躲到 {prop} 后方掩护",
    "step_out_prop": "从 {prop} 走出",
    "prefill_prop": "在 {prop} 处，",
}

PHONE_DEVICE_NAMES = {
    "smartphone": "智能手机",
    "cyberdeck": "赛博接入仓",
    "comms_pad": "通讯终端",
    "telegraph_pad": "以太电报板",
    "arcane_slate": "奥术石板",
}

SEASONAL_UI_LABELS = {
    "intensity_cozy": "悠闲舒适",
    "intensity_balanced": "平衡模式",
    "intensity_harsh": "严苛模式",
    "comfort_sheltered": "室内避风",
    "comfort_cozy": "暖意融融",
    "comfort_crisp": "清冽舒爽",
    "comfort_mild": "温和舒适",
    "comfort_soaked": "衣衫湿透",
    "comfort_chilled": "寒意袭人",
    "comfort_overheated": "闷热难耐",
    "comfort_exposed": "恶劣暴露",
    "festival_stall": "季节与节日特设摊位",
    "festival_limited": "节日限定",
    "seasonal_essential": "当季好物",
    "spirit_bazaar": "灵界夜市",
    "festival_attire": "节日盛装",
    "apex_contract_active": "当季巅峰契约进行中",
    "folklore_surge": "民俗异变高涨",
    "omikuji_blessing": "御神签吉运",
    "omikuji_misfortune": "御神签凶兆",
    "festival_stall_keeper": "当季摊主",
    "festival_stall_open_msg": "广场上的当季庆典摊位已开放。",
}

CONTACT_EXCHANGE_TEMPLATES = {
    "phone": "📱 向{name}询问电话号码/联系方式",
    "correspondence": "📜 将{name}加入通讯录 / 交换联络方式",
    "spirit_relay": "🎐 与{name}调谐灵界传讯（添加联系人）",
}

CONTACT_EXCHANGE_KEYWORDS = (
    "电话号码",
    "联系方式",
    "加入通讯录",
    "交换联络方式",
    "添加联系人",
    "调谐灵界传讯",
)

COMBAT_SIM_STRINGS = {
    "room_name": "战斗模拟室",
    "enter_label": "传送至战斗模拟室",
    "exit_label": "离开模拟室",
    "restore_label": "恢复生命/法力与冷却",
    "restore_notice": "⚡ 生命体征重置舱已启动——生命值、法力值、状态效果与技能冷却已完全恢复。",
    "defeat_reset_notice": "⚡ 模拟终止——队伍阵亡！敌对目标已清除，生命体征已完全恢复。",
    "spawn_random_1": "生成 1 名随机敌人",
    "spawn_weak_1": "生成 1 名弱小敌人",
    "spawn_elite_1": "生成 1 名精英敌人",
    "spawn_boss_1": "生成 1 名首领",
    "spawn_random_multi": "生成多名随机敌人（3–4）",
    "spawn_weak_multi": "生成多名弱小敌人（3–4）",
    "spawn_elite_multi": "生成多名精英敌人（2–3）",
    "blocked_travel": "战斗模拟室已封闭。请使用「离开模拟室」退出。",
    "blocked_commerce": "战斗模拟室内已禁用商店与房产交易。",
}

DESIRE_ROOM_STRINGS = {
    "room_name": "欲望之室",
    "enter_action_label": "进入欲望之室",
    "exit_action_label": "醒来并离开欲望之室",
    "room_normal_female": "女生的卧室",
    "room_normal_male": "男生的卧室",
    "room_normal_neutral": "舒适的卧室",
    "room_succubus": "魅魔之巢",
    "room_moon": "幽谧月华秘室",
    "room_japanese": "日式榻榻米和室",
    "room_lounge": "丝绒酒廊",
    "room_alcove": "私密包厢",
    "room_lounge_suite": "丝绒酒廊与私密包厢",
    "count_1": "1 位伴侣（异性）",
    "count_1_same": "1 位伴侣（同性）",
    "count_2": "2 位伴侣（异性）",
    "count_2_same": "2 位伴侣（同性）",
    "count_3": "3 位伴侣（异性）",
    "count_2_1": "3 位伴侣（2 位异性 + 1 位同性）",
    "summon_contact": "召唤现有战役联系人",
    "back_to_count": "返回伴侣配置",
    "jp_half_cat": "猫耳半兽人（猫耳与猫尾）",
    "jp_full_cat": "完全猫系兽人",
    "jp_half_fox": "狐耳半兽人（狐耳与狐尾）",
    "jp_full_fox": "完全狐系兽人",
    "jump_high_heat": "跳转至高潮前夕（浓情缠绵）",
    "jump_aftercare": "跳转至事后温存（余韵温情）",
    "reset_stamina": "重置体力与不应期",
    "reset_stamina_notice": "⚡ 体力与不应期冷却已清除，可随时开启下一轮。",
    "stage_s1_notice": "✨ 已切换至 S1（柔和恋爱）— 服装已恢复，氛围已重置。",
    "stage_s2_notice": "✨ 已切换至 S2（暧昧升温）— 氛围更加浓烈，服装已恢复。",
    "stage_s3_notice": "✨ 已切换至 S3（初探亲密）— 上衣已松解，情欲逐渐攀升。",
    "stage_s4_notice": "✨ 已切换至 S4（前戏爱抚）— 衣物褪去，沉醉于深层欢愉。",
    "stage_s5_notice": "✨ 已切换至 S5（炽热高潮前）— 心跳狂飙，濒临高潮边缘。",
    "stage_s6_notice": "🌙 已切换至 S6（事后温存）— 余韵缠绵与恢复期已激活。",
    "venue_lounge_notice": "🍸 已移步至隐蔽的丝绒酒廊。",
    "venue_alcove_notice": "🚪 已步入私密的隔音包厢。",
    "bystanders_on_notice": "👀 酒廊周围现已有其他宾客（2 名旁观者）。",
    "bystanders_off_notice": "🤫 丝绒酒廊变得幽静无人（0 名旁观者）。",
    "reroll_label": "切换房间",
    "reroll_notice": "🎲 房间已重置 — 请重新选择主题与伴侣配置。",
    "summon_contact_notice": "✨ {name} 穿过丝绒迷雾来到欲望之室，对你倾心相待。",
    "tune_partner_notice": "🎛️ 已实时更新 {name} 的欲望之室属性设定。",
    "blocked_travel": "无法通过常规移动离开欲望之室。请选择「醒来并离开欲望之室」或使用设置菜单。",
    "blocked_commerce": "欲望之室内无法使用商店或房产交易。",
}

LIVING_WORLD_MESSAGES = {
    "storm_relocation_dm": "{location}附近风雪交加——我们把碰面改到室内的{shelter}吧！",
    "storm_relocation_note": "{location}附近遭遇恶劣天气：与{npc}的碰面已改期至室内{shelter}。",
    "storm_wilderness_headsup_dm": "{location}一带发布了暴风预警——要是还打算前往请务必小心，或者我们改天再约。",
    "storm_wilderness_note": "与{npc}在{location}的户外碰面收到暴风预警（附近无室内避风处；可做好准备前往或顺延改期）。",
    "storm_deadline_raincheck_dm": "{location}外面的风暴实在太猛了——我们先改天再约，等天气放晴再见吧！",
    "gossip_festival_sighting": "有人看见{a}和{b}一起在{venue}附近逛{festival}。",
    "gossip_snowed_in": "{a}和{b}一起在{venue}附近避寒取暖。",
    "gossip_birthday_toast": "有人看见{a}和{b}在{venue}附近举杯庆生。",
    "gossip_spotted_default": "有人看见{a}和{b}一起出现在{venue}附近。",
    "gossip_breakup": "听说{a}和{b}大吵一架后刚刚分手了。",
    "drama_gossip_dm": "你听说{a}和{b}的事了吗？",
    "hangout_ping_festival": "今天{festival}正热闹呢——要不要一起去逛逛？",
    "hangout_ping_storm": "外面天气好糟——要不要一起找个暖和的室内地方躲一躲？",
    "hangout_ping_birthday": "今天是我生日！有空过来一起聚聚吗？",
    "hangout_ping_shameless": "别让我干等啦——过来陪陪我好不好？",
    "hangout_ping_bold": "现在有空吗？过来帮我解解闷吧。",
    "hangout_ping_prude": "如果你今天不算太忙的话，想不想一起见个面？",
    "hangout_ping_default": "嗨，要不要过来一起待会儿？",
}

WEATHER_FRONT_LABELS = {
    "front_spring_monsoon_standard": "春季季风锋面",
    "front_spring_monsoon_post_apoc": "酸雾锋面",
    "front_spring_monsoon_cyberpunk": "霓虹酸雨飑",
    "front_spring_monsoon_dark_fantasy": "灰烬血雾锋",
    "front_spring_monsoon_sci_fi": "离子风暴锋面",
    "front_spring_petal_gale_standard": "春风狂飑锋",
    "front_spring_petal_gale_post_apoc": "辐射尘涌锋",
    "front_spring_petal_gale_cyberpunk": "热雾狂流锋",
    "front_spring_petal_gale_dark_fantasy": "空洞阴风锋",
    "front_spring_petal_gale_sci_fi": "急流切变锋面",
    "front_midsummer_heatwave_standard": "盛夏热浪锋",
    "front_midsummer_heatwave_post_apoc": "废土灼热锋",
    "front_midsummer_heatwave_cyberpunk": "电网热穹顶",
    "front_midsummer_heatwave_dark_fantasy": "疫热闷潮锋",
    "front_midsummer_heatwave_sci_fi": "太阳耀斑锋面",
    "front_summer_squall_line_standard": "夏季雷暴锋线",
    "front_summer_squall_line_post_apoc": "辐射雷暴锋",
    "front_summer_squall_line_cyberpunk": "过载电暴锋",
    "front_summer_squall_line_dark_fantasy": "灰烬狂霆锋",
    "front_summer_squall_line_sci_fi": "离子狂暴锋面",
    "front_autumn_typhoon_standard": "秋季台风锋",
    "front_autumn_typhoon_post_apoc": "黑雨气旋锋",
    "front_autumn_typhoon_cyberpunk": "铬雨酸台风",
    "front_autumn_typhoon_dark_fantasy": "厄雨洪潮锋",
    "front_autumn_typhoon_sci_fi": "轨道气旋锋面",
    "front_autumn_mist_bank_standard": "秋雾沉降带",
    "front_autumn_mist_bank_post_apoc": "硫沼雾瘴锋",
    "front_autumn_mist_bank_cyberpunk": "霓虹烟雾逆温",
    "front_autumn_mist_bank_dark_fantasy": "墓雾阴霾锋",
    "front_autumn_mist_bank_sci_fi": "凝汽薄纱锋面",
    "front_winter_cold_snap_standard": "寒冬强寒潮",
    "front_winter_cold_snap_post_apoc": "核冬严霜锋",
    "front_winter_cold_snap_cyberpunk": "极寒冻风锋",
    "front_winter_cold_snap_dark_fantasy": "刺骨寒锋",
    "front_winter_cold_snap_sci_fi": "超低温冰锋",
    "front_winter_whiteout_drift_standard": "深冬酷寒锋",
    "front_winter_whiteout_drift_post_apoc": "灰雪寒流带",
    "front_winter_whiteout_drift_cyberpunk": "化学冻霰锋",
    "front_winter_whiteout_drift_dark_fantasy": "灰霜冻云锋",
    "front_winter_whiteout_drift_sci_fi": "冰霜寒流锋面",
    "advisory_2d_metro": "都会气象预警：两天后将有{front}席卷本区，请提前规划户外行程并备好防护装备。",
    "advisory_2d_student": "校园气象提示：两天后预计将迎来{front}——出行穿过校园时别忘了带伞或添衣。",
    "advisory_1d_metro": "都会气象预警：{front}将于明日抵达各城区，户外通行时间可能延长，请做好防护准备。",
    "advisory_1d_student": "校园气象提示：{front}明天就要到了！出门前记得带好防风防雨装备。",
    "advisory_hud_2d": "{front}将在两天后抵达",
    "advisory_hud_1d": "{front}将于明日抵达",
    "severity_moderate": "中度锋面",
    "severity_severe": "强力锋面",
    "travel_delay_badge": "天气延误",
    "travel_delay_mitigated_badge": "装备减缓",
}

CALENDAR_PASS_C2_LABELS = {
    "player_birthday_toast_title": "生日快乐！",
    "shared_birthday_toast_note": "与{names}同天过生日！",
    "player_birthday_dm_1": "生日快乐！希望你今天能抽空放松一下——晚点如果想一起庆祝随时告诉我。",
    "player_birthday_dm_2": "祝你今天生日快乐，万事顺意！别忘了给自己买点甜点好好庆祝一番。",
    "player_birthday_dm_3": "特意抢在前面祝你生日快乐！愿你度过格外精彩的一天。",
    "player_birthday_dm_romantic": "生日快乐，亲爱的。只要你今天有安静的空档，我真的很想和你一起度过。",
    "player_birthday_dm_household": "生日快乐！家里大家今天都在惦记着你——有空记得回家聚聚。",
    "festival_callback_dm_last_year": "还在回味去年{festival}的热闹场景——今天要不要再一起创造些新回忆？",
    "festival_callback_dm_prior_year": "转眼自第{year}年之后{festival}又到了！如果今天有空，我们一起聚聚吧。",
    "treat_fantasy_name": "蜜香炉烤酥挞 [Birthday Treat]",
    "treat_fantasy_desc": "酒馆炉边刚出炉的蜂蜜无花果酥挞，老板免费赠送的生日贺礼。",
    "treat_modern_name": "手作庆生千层切块 [Birthday Treat]",
    "treat_modern_desc": "淋上香草糖霜的精致千层蛋糕切块，店铺为您免费奉上的生日招待。",
    "treat_cyberpunk_name": "合成浆果冻杯 [Birthday Treat]",
    "treat_cyberpunk_desc": "吧台调制师为庆祝您生日而免费招待的微光冷萃浆果冻杯。",
    "treat_sci_fi_name": "水培花蜜酥点 [Birthday Treat]",
    "treat_sci_fi_desc": "空间站吧台零信用点免费派发的生日限定甜点。",
    "treat_post_apoc_name": "配给蜂蜜小蛋糕 [Birthday Treat]",
    "treat_post_apoc_desc": "用珍贵蜂蜜烘焙而成的稀罕甜糕，店家免费赠予您的生日心意。",
    "treat_steampunk_name": "发条焦糖闪电泡芙 [Birthday Treat]",
    "treat_steampunk_desc": "撒满金丝拉糖的咖啡馆招牌泡芙，作为您的免费生日招待。",
    "gift_fantasy_name": "丝带纪念香囊",
    "gift_fantasy_desc": "缝制精细的小香囊，内附干花香草与一封手写生日贺笺。",
    "gift_modern_name": "系带纪念礼盒",
    "gift_modern_desc": "包装精致的小礼盒，丝带下方夹着一张写满温情祝福的生日卡片。",
    "gift_cyberpunk_name": "全息丝带礼匣",
    "gift_cyberpunk_desc": "小巧的哑光便携礼匣，封口全息丝带中录有专属于您的生日祝福语音。",
    "gift_sci_fi_name": "时计铭刻纪念盒",
    "gift_sci_fi_desc": "掌心大小的纪念合金匣，表面铭刻着温馨的生日贺辞。",
    "gift_post_apoc_name": "麻绳纪念小铁盒",
    "gift_post_apoc_desc": "擦拭得发亮的便携小铁盒，麻绳内装着珍藏果糖与真诚的生日祝愿。",
    "gift_steampunk_name": "雕花黄铜纪念匣",
    "gift_steampunk_desc": "系着天鹅绒丝带的黄铜雕花小匣，附带一张手写生日贺卡。",
    "op_classes_suspended": "今日停课",
    "op_campus_open_visitors": "校园向访客开放",
    "op_extended_hours_until": "延长营业至 {time}",
    "op_storm_shelter_advisory": "风暴避险提示",
    "op_weather_front": "气象锋面：{front}",
    "op_festival_eve_prep": "庆典前夜筹备",
    "op_morning_after_late_start": "节后清晨延后作息",
    "op_seasonal_venue_pivot": "冬季场地闭馆改道",
    "op_sunset_curfew": "日落宵禁 ({time})",
    "festival_dm_fallback": "今天是{festival}——希望你也能抽空感受一下节日的氛围！",
    "npc_birthday_reminder_dm": "温馨提醒：今天是{name}的生日，如果你想顺路去看看或带份礼物的话别忘了哦！",
    "npc_birthday_self_dm": "嗨，刚想起今天是我的生日——如果你今天有空的话告诉我一声，一起聚聚！",
    "birthday_dropby_visit_label": "带着生日礼物顺路拜访",
    "winter_off_season_label": "冬季休业期",
    "winter_off_season_closed_badge": "休业中（冬季淡季）",
    "winter_off_season_quiet_badge": "淡季（安静）",
    "winter_off_season_seaside_reason": "海滨小屋关闭（冬季休业期）",
    "winter_off_season_pool_reason": "游泳馆关闭（冬季休业期）",
    "winter_off_season_quiet_reason": "冬季休业期（安静）",
}

NPC_DRIVE_LABELS = {
    "wants_romance": "渴望浪漫",
    "lustful": "情欲炽盛",
    "afterglow": "欢愉余韵",
}

INTIMACY_STAGE_LABELS = {
    "soft_romance": "轻柔浪漫",
    "charged": "暗流涌动",
    "early_intimacy": "初涉亲密",
    "foreplay": "前戏缠绵",
    "intercourse": "深度交融",
    "aftercare": "事后温存",
}

INTIMATE_AXIS_LABELS = {
    "openness": {
        "modest": "矜持 — 羞耻心壁垒较高；在建立深厚私密信任前严格偏向浪漫情感",
        "reserved": "含蓄 — 注重私密时机；当彼此爱意升温后会自然放开",
        "bold": "大胆 — 无论过往经验如何，姿态上都主动调情且毫不拘束",
        "shameless": "放纵 — 对欲望毫无言语遮掩；直白挑逗且迫切渴望",
    },
    "demeanor": {
        "witty": "机敏 — 轻快打趣、灵动微笑，以及在触碰间隙流露的温暖幽默",
        "tender": "温柔 — 轻声呢喃、绵长暖意，以及深挚的情感依恋",
        "composed": "沉稳 — 冷静从容的克制，伴有克制低沉的语调",
        "ardent": "炽热 — 呼吸急促、情感奔放，毫不掩饰倾泻而出的声息热情",
        "candid": "坦率 — 直截了当的诚实，坦然道出内心感受与渴望",
        "bashful": "羞怯 — 真挚恳切、容易慌乱停顿，带着惹人怜爱的害羞",
        "sultry": "妩媚 — 慵懒沙哑的诱惑力，眼波流转间自带摄人心魄的从容",
    },
    "dynamic": {
        "commanding": "主导 — 率先采取肢体主动、掌控局面并设定节奏",
        "provocateur": "挑衅 — 试探边界、撩拨张力，考验你能否跟上节奏",
        "surrendering": "顺从 — 渴望将掌控权交给自信的伴侣，由对方主导节奏",
        "voracious": "贪欢 — 私下里永不满足的渴望，追求持久耐力与反复亲密",
        "unhurried": "舒缓 — 细细品味循序渐进的铺垫、绵长爱抚与轻柔步调",
        "devoted": "奉献 — 热衷于细致入微的付出，将伴侣的欢愉置于首位",
        "reciprocal": "互融 — 讲究有来有往的平衡，在主导与顺从间流畅切换",
    },
}

ACADEMIC_STRINGS = {
    "nav_academics": "学业",
    "academic_main_badge": "学业主线",
    "academic_year_title": "学年历程",
    "slot_extra": "全力听讲",
    "slot_attended": "已出勤",
    "slot_daydream": "课堂走神",
    "slot_excused": "已请假",
    "slot_skipped": "旷课",
    "slot_waived": "免修停课",
    "slot_pending": "待上课",
    "load_error": "无法加载学业档案。",
    "loading": "正在加载学业记录……",
    "unavailable": "当前存档暂无学业记录。",
    "morning_slot": "上午课程",
    "afternoon_slot": "下午课程",
    "exam_paper_n": "第 {number} 卷",
    "year_n": "第 {year} 学年",
    "term_n": "第 {term} 学期",
    "school_break": "假期休课",
    "exam_day_now": "考试日",
    "days_to_exam": "距考试 {days} 天",
    "studied_today": "今日已自习",
    "not_studied_today": "今日未自习",
    "excused_passes": "请假条：{count}",
    "att_on_time": "准时",
    "att_late": "迟到",
    "att_excused": "请假",
    "att_skipped": "旷课",
    "timetable_heading": "今日课表",
    "exam_schedule_badge": "考试日程",
    "terms_heading": "各学期成绩",
    "term_short": "第{term}期",
    "active_arc": "当前学期事件线",
    "campus_scars": "校园余波",
    "past_years": "往年成绩单",
    "leaderboard_heading": "本班成绩榜",
    "student_count": "{count} 名学生",
    "rank_up": "排名上升",
    "rank_down": "排名下降",
    "rank_steady": "排名不变",
    "you": "你",
    "status_suspended": "停学中",
    "scar_status_active": "生效中",
    "student_fallback": "学生",
    "snow_closure_notice": "暴雪停课通知 — 校园周边交通因积雪中断，今日课程全部免除。",
    "peerpulse_rank_one": "成绩榜大洗牌：{who} 刚刚冲上了全班第一！半个班的人都想借笔记本看。",
    "peerpulse_bottom_three": "公告栏上不太妙——听说 {who} 掉进了全班倒数前三。该去图书馆临时抱佛脚了。",
    "peerpulse_report_card": "第 {term} 学期成绩单{grade_note}已正式张贴——教室公告栏前早已水泄不通。",
    "peerpulse_snow_closure": "昨晚暴雪导致当地交通全面停运——学校临时宣布暴雪停课一天！",
    "peerpulse_scar_early_curfew": "新的提前宵禁生效后，校门 17:00 准时落锁——所有人都在巡查开始前赶着离校。",
    "peerpulse_scar_condemned_wing": "封闭楼翼今天挂上了大锁和黄色警戒线，没人说得清到底是什么逼停了整栋楼。",
    "peerpulse_scar_club_lockout": "学期风波之后，所有社团活动室被无限期封锁——社长们正四处奔走找落脚点。",
    "peerpulse_scar_conduct_crackdown": "校方本周启动了严格的纪律整顿巡查——对迟到与逃课零容忍。",
}

SCHOOL_BANNER_STRINGS = {
    "someone": "某人",
    "conflict_warning": "与 {name} 在 {time} 的约定冲突",
    "study_button": "学期自习 ({minutes}分钟)",
    "study_header": "自主学习",
    "paper_morning": "上午核心考卷",
    "paper_afternoon": "下午实操考卷",
    "exam_focus": "专注作答",
    "exam_steady": "稳健作答",
    "exam_gamble": "放手一搏",
    "paper_n": "第 {number} 卷",
    "final_exam": "期末大考",
    "late_penalty": "迟到 (-1 分)",
    "on_time": "准时",
    "minutes_left": "剩余 {minutes} 分钟",
    "off_campus_rush": "不在校园内 — 赶往校园",
    "extra_effort": "全力听讲",
    "regular_effort": "正常听讲",
    "daydream": "走神发呆",
    "period_n": "第 {slot} 节",
    "conduct_crackdown": "纪律整顿",
    "excused_pass": "使用请假条",
}

SOCIAL_OVERHAUL_LABELS = {
    "traits": {
        "outgoing": "外向开朗",
        "reserved": "内敛沉静",
        "easygoing": "随和淡然",
    },
    "hobbies": {
        "reading": "阅读",
        "sketching_art": "素描与绘画",
        "music_performance": "音乐与演奏",
        "athletics_sparring": "运动与切磋",
        "cooking_baking": "烹饪与烘焙",
        "tinkering_crafts": "手工与改装",
        "gaming_arcades": "游戏与街机",
        "stargazing_outdoors": "观星与户外",
        "alchemy_brewing": "炼金与调制",
        "coding_netrunning": "编程与网络潜行",
        "research_mysteries": "探索谜团",
        "cafe_hopping": "探访咖啡馆",
        "meditation_shrine": "冥想与参拜神社",
        "street_exploration": "街头探索",
    },
    "topics": {
        "books_lore": "书籍、历史与典故",
        "food_drink": "美食、烹饪与饮品",
        "art_music": "艺术、音乐与表演",
        "sports_training": "运动、体能与切磋",
        "craft_tech_magic": "工艺、科技与奥术理论",
        "games_hobbies": "游戏、解谜与消遣",
        "local_gossip": "街头八卦与社交趣闻",
        "mysteries_rumors": "谜团、秘密与离奇传闻",
        "nature_travel": "自然、天象与旅行",
        "philosophy_duty": "抱负、责任与理想",
        "romance_relationships": "恋爱、心动与感情",
        "rules_politics": "规矩、权威与地方政治",
        "urban_legends_folklore": "都市传说与民俗",
        "anomalies_occult": "异常现象与神秘学",
        "spirit_folklore_creatures": "灵庭与民俗异兽",
    },
    "topic_context_fantasy": {
        "anomalies_occult": "奥术生灵与契约秘闻",
    },
    "weather_groups": {
        "sunny_clear": "晴朗碧空",
        "breeze_mild": "微风和煦",
        "fog_overcast": "雾霭阴天",
        "rain_storms": "风雨雷暴",
        "snow_cold": "瑞雪清寒",
    },
    "social_categories": {
        "friendly": "友善",
        "funny": "风趣",
        "deep": "深入",
        "flirty": "暧昧",
        "lewd": "露骨",
        "bold": "大胆",
        "quest": "任务",
        "utility": "实用",
        "exit": "告别",
    },
    "energy_bands": {
        "lively": "精力充沛",
        "engaged": "兴致勃勃",
        "winding_down": "渐感疲倦",
        "drained": "精力耗尽",
    },
    "vibe_tiers": {
        "clicking": "十分投缘",
        "warm": "融洽温暖",
        "casual": "轻松随意",
        "awkward": "略显尴尬",
    },
    "pills": {
        "hobby_unlocked": "解锁爱好",
        "liked_topic_unlocked": "发现喜爱话题",
        "disliked_topic_unlocked": "发现讨厌话题",
        "seasonal_taste_unlocked": "发现季节偏好",
        "second_wind": "重振精神",
        "milestone_gate_close_friend": "羁绊待更进一步",
        "milestone_gate_confidant": "至交羁绊待启",
        "extended_stay_energy_depleted": "挽留时间耗尽",
    },
    "settings": {
        "show_social_meter": "显示社交精力条与挽留倒计时",
        "show_social_meter_desc": "在对话期间显示社交精力进度条与挽留回合倒计时",
    },
}

COMBAT_CLASSIFIER_KEYWORDS = {
    "quick": (
        "快速", "疾刺", "快攻", "突刺", "轻击", "迅捷", "闪击", "刺击", "快斩",
    ),
    "defend": (
        "防御", "格挡", "掩体", "躲", "闪避", "招架", "护住", "蹲下",
        "架住", "防备", "躲避", "掩护",
    ),
    "heavy": (
        "重击", "劈砍", "猛砸", "猛击", "蓄力", "全力", "横扫", "重劈", "冲锋", "砸下",
    ),
    "flee": (
        "逃跑", "撤退", "逃走", "脱身", "逃离", "溜走", "撤离",
    ),
    "parley": (
        "谈判", "说服", "安抚", "交涉", "投降", "劝说", "停战", "挑衅", "周旋",
    ),
    "item": (
        "使用", "喝下", "饮用", "投掷", "丢出", "涂抹", "绷带", "药水", "药剂", "手雷",
    ),
}

COMBAT_BRIDGE_LABELS = {
    "mod.weather_active": "天气",
    "mod.wet": "潮湿",
    "mod.study_fatigue": "学习疲惫",
    "mod.mental_burnout": "精神倦怠",
    "mod.refreshed_mind": "神清气爽",
    "mod.ambush": "伏击先制",
    "mod.combat_vanished": "隐匿脱战",
    "mod.hidden": "潜行伏击",
    "mod.cover": "掩体",
    "mod.cover_light": "轻型掩体",
    "mod.cover_heavy": "重型掩体",
    "mod.prone": "倒地",
    "mod.restrained": "受缚",
    "mod.low_light": "弱光环境",
    "mod.acoustic_alert": "声响警戒",
    "mod.brace_take_cover": "稳住身形并躲入「{prop}」后掩护",
    "mod.break_free": "挣脱束缚",
    "mod.synergy_followup": "信赖协同",
    "mod.guardian_intercept": "守护拦截",
    "mod.morale_parley": "士气震慑",
    "mod.composure_buffer": "战后镇定缓冲",
    "mod.tactical_intel": "战术情报",
    "mod.masked_identity": "蒙面身份",
    "mod.authority_standing": "阵营威望",
    "impact.camaraderie": "并肩情谊 (+{amount})",
    "impact.synergy_followup": "信赖同伴协同追击",
    "impact.guardian_intercept": "挚爱守护致命拦截",
    "impact.hospital_checkin_dm": "同伴医院探望消息",
    "impact.composure_buffer": "战后心绪平复缓冲",
    "impact.garment_wear": "衣物磨损与仪态",
    "impact.acoustic_alert": "触发声响警戒",
    "impact.tactical_intel": "案件板战术情报",
    "impact.witness_rumor": "目击者传开战斗风声",
    "impact.witness_crime": "目击者举报违法冲突",
    "impact.peerpulse_buzz": "PeerPulse 战斗热议",
    "impact.threat_clock_up": "威胁时钟推进 (+1)",
    "impact.threat_clock_down": "威胁时钟回退 (-1)",
    "impact.medical_excuse": "已登记校园病假条",
    "dm.hospital_checkin": "喂——听说你刚才被紧急撤离并送到{location}接受救治了。好好休息，恢复了告诉我一声。",
    "peerpulse.combat_notable": "{location}一带刚爆发了一场引人注目的冲突，大家还在议论当时的战况。",
    "peerpulse.combat_extraction": "听说今天有人在战斗中受创，被紧急送往{location}救治——希望人平安无事。",
}

QUALITY_LABELS_BY_GENRE = {
    "fantasy": {
        "gear": {"crude": "粗糙", "standard": "标准", "fine": "精工", "masterwork": "杰作"},
        "clothing": {"crude": "土纺", "standard": "标准", "fine": "精裁", "masterwork": "皇家定制"},
    },
    "modern": {
        "gear": {"crude": "军余品", "standard": "制式出厂", "fine": "竞赛级", "masterwork": "定制款"},
        "clothing": {"crude": "二手淘货", "standard": "日常", "fine": "精品店", "masterwork": "匠心手作"},
    },
    "high_school": {
        "gear": {"crude": "军余品", "standard": "制式出厂", "fine": "竞赛级", "masterwork": "定制款"},
        "clothing": {"crude": "二手淘货", "standard": "日常", "fine": "精品店", "masterwork": "匠心手作"},
        "props": {"crude": "经济款", "standard": "日常", "fine": "优选", "masterwork": "匠心手作"},
    },
    "sci_fi": {
        "gear": {"crude": "废料拼装", "standard": "军规制式", "fine": "精密校准", "masterwork": "巅峰原型"},
        "clothing": {"crude": "街头级", "standard": "标准剪裁", "fine": "设计师款", "masterwork": "旗舰高定"},
    },
    "steampunk": {
        "gear": {"crude": "粗铸", "standard": "工坊级", "fine": "发条精调", "masterwork": "大巧匠级"},
        "clothing": {"crude": "素织", "standard": "裁缝铺", "fine": "专属量裁", "masterwork": "沙龙高定"},
    },
    "nuclear_post_apocalypse": {
        "gear": {"crude": "拼凑", "standard": "拾荒回收", "fine": "加固", "masterwork": "战前全新"},
        "clothing": {"crude": "补丁", "standard": "搜刮", "fine": "修补完好", "masterwork": "避难所珍藏"},
    },
}

ENCHANTMENT_LABELS_BY_GENRE = {
    "fantasy": {
        "none": "未附魔",
        "minor": "初级附魔",
        "major": "高级附魔",
        "mythic": "神话圣物",
    },
    "steampunk": {
        "none": "未注能",
        "minor": "以太微触",
        "major": "以太灌注",
        "mythic": "以太杰作",
    },
    "anomalous": {
        "none": "凡俗",
        "minor": "III级 — 潜伏",
        "major": "II级 — 共鸣",
        "mythic": "I级 — 至高",
    },
    "non_magic": {
        "none": "凡俗",
        "minor": "凡俗",
        "major": "凡俗",
        "mythic": "凡俗",
    },
}

WEAPON_ARCHETYPE_LABELS = {
    "arming_sword": "武装剑",
    "bastard_sword": "手半剑",
    "pollaxe": "长柄斧",
}

EQUIPMENT_UI_LABELS = {
    "stance_versatile_braced": "双手稳固握持",
    "projectile_base": "弹药基础伤害",
    "noise": "噪音",
    "concealment": "隐蔽度",
    "thermal_insulated": "保暖",
    "thermal_breathable": "透气",
    "thermal_rainproof": "防雨",
    "thermal_hazard_seal": "防化密封",
    "visibility_concealable": "可隐藏",
    "visibility_overt_light": "外显（轻型）",
    "visibility_overt_heavy": "外显（重型）",
    "melee_power": "近战威力",
    "ranged_power": "远程威力",
    "melee_mult": "近战倍率",
    "style": "风格",
    "carry_bonus": "负重加成",
    "study_focus": "学习专注",
}

WORKSHOP_UI_LABELS = {
    "tab": "工坊",
    "title": "匠心工坊",
    "subtitle": "精进工艺、调谐附魔或净化诅咒。",
    "all_eligible": "全部可用",
    "equipped": "已装备",
    "backpack": "背包",
    "upgrade_quality": "提升品质",
    "upgrade_enchantment": "提升附魔",
    "reattune": "重新调谐",
    "cleanse_curse": "净化诅咒",
    "rename": "重命名",
    "theme_fire": "火",
    "theme_ice": "冰",
    "theme_shock": "雷电",
    "theme_poison": "剧毒",
    "theme_holy": "神圣",
    "theme_dark": "暗影",
    "theme_earth": "大地",
    "theme_water": "水",
    "theme_wind": "风",
    "theme_arcane": "奥术",
    "theme_defense": "防御",
    "theme_agility": "敏捷",
    "theme_electric": "电",
    "theme_bio": "生化",
    "theme_aether": "以太",
    "theme_physical": "物理",
    "before": "升级前",
    "after": "升级后",
    "cost": "费用",
    "discount": "折扣",
    "apply": "应用",
    "capped": "场所上限",
    "max_reached": "已达上限",
    "locked": "已锁定",
    "empty": "背包中没有符合条件的装备。",
    "no_themes": "暂无可用附魔主题。",
    "rename_placeholder": "输入自定义名称...",
    "rename_save": "保存名称",
    "rename_unlocked_hint": "达到杰作 (Q4) 或神话 (E3) 后可自定义重命名。",
    "magic_disabled_note": "本剧本已禁用魔法强化。",
    "confirm_failed": "工坊强化失败。",
    "success": "工坊强化已应用！",
    "curse_cleansed": "诅咒已净化！",
    "pact_bound_locked": "契约绑定物品无法在工坊改造。",
    "quest_locked": "任务锁定物品无法在工坊改造。",
    "relic_locked": "民俗典籍圣物已锁定属性与附魔阶位。",
    "phone_disabled": "工坊仅限在实体店铺当面使用。",
    "closed_venue": "工坊在营业时间外已打烊。",
}


