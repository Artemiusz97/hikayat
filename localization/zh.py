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

    # 4. Slot Type Fallbacks
    "slot_weapon": ("武器",),
    "slot_shield": ("盾牌",),
    "slot_head": ("头部", "头盔"),
    "slot_bottom": ("下装", "裤子"),
    "slot_gloves": ("手套",),
    "slot_shoes": ("鞋子",),
    "slot_top": ("上装",),
    "slot_armor": ("护甲", "盔甲"),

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
    "双手剑", "巨剑", "大剑", "战戟", "长矛", "双手战锤", "长弓", "十字弩", "重火枪"
)

TWO_HANDED_KEYWORDS = (
    "双手", "巨剑", "大剑", "双手剑", "战戟", "长弓", "弩", "重锤"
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
