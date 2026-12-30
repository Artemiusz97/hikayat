# Chinese Mandarin (zh) mechanics dictionary for Hikayat
from __future__ import annotations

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
    "Frostbitten": "霜蚀",
    "Voltaic": "伏电",
    "Venom-Gorged": "饱毒",
    "Umbral": "暗影",
    "Sanctified": "圣化",
    "Mind-Warped": "精神扭曲",
    "Cinder-Clad": "烬甲",
    "Aether-Bound": "以太缠身",
    "Berserking": "狂暴",
    "Armored-Plated": "厚甲",
    "Regenerating": "再生",
    "Thorns-Carapace": "荆棘甲壳",
    "Siphoning": "虹吸",
    "Iron-Willed": "钢铁意志",
    "Chem-Frenzied": "药剂狂乱",
    "Tactician": "战术家",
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
SPEAK_WITH_NPC_TEMPLATE = "与{name}交谈"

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
    "magic": (
        "施法", "法术", "咒语", "火矢", "火球", "暗影箭",
        "冰锥", "闪电", "治疗", "诅咒", "召唤",
        "瞬发", "速发", "快施", "过载", "超载", "强效施法",
        "心灵尖刺", "圣光火花", "毒液飞镖",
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
    "purified_relic": "净化圣物",
    "cursed_relic": "诅咒圣物",
    "signature_passive": "专属被动",
    "anomalous_passives": "异常被动",
    "granted_spell": "附赠法术",
    "mod_slots": "改装 {used}/{max}",
    "installed_mods": "已安装改装件",
    "grouped_wards": "复合防护",
    "elemental_resistances": "元素抗性",
    "wards_passives_title": "防护、抗性与装备被动",
    "grouped_wards_label": "复合防护",
    "elemental_resistances_label": "元素抗性",
    "regen_label": "回复效果",
    "status_resistances_label": "状态抗性",
    "active_passives_label": "生效装备被动",
    "cursed_warnings_label": "诅咒圣物警示",
    "no_wards_or_passives": "暂无生效的防护、抗性或装备被动。",
    "buildcraft_stats_label": "构筑战斗属性",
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
    "reforge_affix": "重铸词条",
    "switch_passive": "切换被动",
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
    "theme_psychic": "灵能",
    "install_mod": "安装改装件",
    "remove_mod": "拆卸改装件",
    "mods_will_be_stripped": "觉醒该装备将卸下已安装的改装件，并折抵已付改装费用的 50%。",
    "mod_refund_exceeds_fee": "改装件退还额度超过觉醒费用，本次升级费用封底为 0。",
    "legacy_affixes_will_reroll": "重新调谐时，旧版附魔词条将被干净地重新随机生成。",
    "mods_title": "改装件与配件",
    "mod_slots": "改装 {used}/{max}",
    "no_mods_installed": "未安装改装件。",
    "no_compatible_mods": "暂无兼容改装件。",
    "mod_refund_preview": "退还：+{amount}",
    "mod_group_occupied": "安装位组已占用",
    "conversion_mod_conflict": "每件武器仅限安装一个元素转化改装件",
    "added_affixes": "新增词条",
    "removed_affixes": "移除词条",
    "signature_passive_preview": "专属被动预览",
    "mod_installed": "改装件已安装！",
    "mod_removed": "改装件已拆卸！",
    "choose_affix": "选择词条",
    "choose_passive": "选择被动分支",
    "replace_affix": "要替换的词条",
    "passive_switched": "专属被动已切换！",
    "affix_reforged": "词条已重铸！",
    "current_branch": "当前分支",
    "branch_a": "分支 A",
    "branch_b": "分支 B",
    "coexists_note": "此装备可同时搭载改装件与附魔（最多1个元素转化来源）。",
    "legacy_reforge_hint": "请先重新调谐此旧版装备一次，以迁移词条后再进行重铸",
}

ELEMENT_LABELS = {
    "physical": "物理",
    "ballistic": "弹道",
    "explosive": "爆炸",
    "energy": "能量",
    "fire": "火",
    "water": "水",
    "wind": "风",
    "earth": "大地",
    "ice": "冰",
    "electric": "电",
    "bio": "生化",
    "arcane": "奥术",
    "holy": "神圣",
    "dark": "暗影",
    "psychic": "灵能",
    "lightning": "闪电",
    "arc_emp": "电弧 / 电磁脉冲",
    "poison": "剧毒",
    "toxin": "毒素",
    "aether": "以太",
    "cognito": "认知",
    "neural": "神经",
    "frost": "寒霜",
    "cryo": "低温",
}

SCANDAL_STRINGS = {
    "scandal_kin_exposed": "{witness}刚在{location}撞见{player}和{partner}举止过分亲密——所有人都不敢相信兄妹/姐弟之间竟越过了这条界线！",
    "scandal_authority_exposed": "消息迅速传开：{witness}在{location}撞见{player}与{partner}有不正当关系，高层对此震怒。",
    "scandal_rival_exposed": "背叛传闻瞬间引爆：{witness}发现{player}在{location}私会{partner}，敌对派系已斥之为通敌！",
    "scandal_infidelity_exposed": "重大丑闻：{witness}在{location}当场撞见{player}背着伴侣与{partner}幽会！",
    "hush_secret_label": "让{witness}对您和{partner}的事保密（起誓守秘）",
}

GROUPED_WARD_LABELS = {
    "thermal_ward": "热能防护",
    "storm_ward": "风暴防护",
    "terra_ward": "大地防护",
    "hazard_ward": "危害防护",
    "astral_ward": "星界防护",
}

AFFIX_LABELS = {
    "atk_pct": "攻击%",
    "matk_pct": "魔攻%",
    "acc": "命中",
    "macc": "法术命中",
    "crit": "暴击率",
    "crit_damage": "暴击伤害",
    "execute_bonus": "处决加成",
    "bleed_chance": "流血几率",
    "first_strike_crit": "先手暴击",
    "spell_crit_bonus": "法术暴击",
    "fire_convert": "火焰转化",
    "water_convert": "水系转化",
    "wind_convert": "风系转化",
    "earth_convert": "大地转化",
    "ice_convert": "冰系转化",
    "electric_convert": "雷电转化",
    "bio_convert": "生化转化",
    "arcane_convert": "奥术转化",
    "holy_convert": "神圣转化",
    "dark_convert": "暗影转化",
    "psychic_convert": "灵能转化",
    "armor_penetration": "护甲穿透",
    "poise_shred": "韧性削减",
    "lifesteal": "生命偷取",
    "ambush_bonus": "伏击加成",
    "elemental_amp": "元素增幅",
    "init_mod": "先攻",
    "stun_res": "眩晕抗性",
    "knockdown_res": "击倒抗性",
    "hazard_res": "危害抗性",
    "dt_bonus": "物理减伤",
    "magic_dt": "魔法减伤",
    "eva": "闪避",
    "block_chance": "格挡率",
    "counter_thorns": "反伤荆棘",
    "riposte_chance": "反击几率",
    "guard_bonus": "格挡防御加成",
    "status_duration": "状态持续时间",
    "thermal_ward": "热能防护",
    "storm_ward": "风暴防护",
    "terra_ward": "大地防护",
    "hazard_ward": "危害防护",
    "astral_ward": "星界防护",
    "physical_res": "物理抗性",
    "omni_res": "全属性抗性",
    "max_hp": "生命上限",
    "max_mp": "法力上限",
    "hp_regen": "生命回复",
    "mp_regen": "法力回复",
    "mp_on_hit": "命中回蓝",
    "hp_on_kill": "击杀回血",
    "mp_on_kill": "击杀回蓝",
    "stealth": "潜行",
    "thermal_comfort": "体温舒适",
    "cha": "魅力",
    "per": "感知",
    "carry_bonus": "负重加成",
}

MOD_LABELS = {
    "sound_suppressor": "消音器",
    "recoil_compensator": "后坐力补偿器",
    "rifled_accelerator": "收束器 / 线膛加速器",
    "reflex_sight": "反射式瞄具",
    "precision_scope": "智能 / 精密瞄准镜",
    "thermal_targeter": "热成像瞄准器",
    "angled_foregrip": "斜角前握把",
    "stabilizer_bipod": "稳定两脚架 / 支架",
    "underbarrel_shock_mount": "下挂电击组件",
    "match_grade_receiver": "穿甲 / 竞赛级机匣",
    "hair_trigger_cycling": "灵敏扳机 / 高速复进",
    "arc_capacitor_core": "电弧 / 等离子电容核心",
    "serrated_edge": "锯齿 / 微磨锋刃",
    "weighted_tungsten_core": "加重钨钢核心",
    "monomolecular_arc_edge": "单分子 / 电弧刃口",
    "ergonomic_tac_wrap": "人体工学战术缠带",
    "counterweighted_pommel": "配重剑首",
    "matte_stealth_finish": "哑光隐蔽涂层",
    "bio_edge_treat": "腐蚀 / 生化刃面处理",
    "ballistic_weave_layer": "防弹编织层",
    "level_iv_ceramic_insert": "IV级陶瓷插板",
    "anti_puncture_mesh": "防穿刺网层",
    "ablative_energy_plating": "烧蚀能量护板",
    "thermal_insulation_lining": "保温隔热内衬",
    "nbc_bio_hazard_seal": "三防 / 生化密封层",
    "acoustic_dampening_mesh": "声学降噪网",
    "faraday_surge_lining": "法拉第防涌内衬",
    "servo_assist_frame": "伺服助力框架",
    "biometric_auto_injector": "生物自动注射器",
    "active_camo_shroud": "主动光学迷彩罩",
    "tactical_hud_visor": "战术HUD面罩",
    "reinforced_breacher_boss": "强化破门盾突",
    "flash_hider_shroud": "消焰护罩",
    "heavy_muzzle_brake": "重型炮口制退器",
    "bureau_telemetry_optic": "调查局遥测瞄具",
    "brass_vernier_sight": "黄铜游标瞄具",
    "tactical_laser_module": "战术激光模块",
    "bayonet_lug_rig": "刺刀座组件",
    "overpressure_chamber": "超压膛室",
    "clockwork_autoloader": "发条自动装填机",
    "prismatic_focus_lens": "棱镜聚焦透镜",
    "cryo_heatsink_shroud": "低温散热护罩",
    "overcharge_flux_coil": "过载磁通线圈",
    "cryo_phase_cell": "低温相变电池",
    "thermal_plasma_core": "热能等离子核心",
    "magnetic_recoil_gyro": "磁力后坐陀螺仪",
    "composite_recurve_limbs": "复合反曲弓臂",
    "heavy_winch_drawstring": "重型绞盘弓弦",
    "string_silencer_whiskers": "弓弦消音毛球",
    "tension_cam_pulley": "张力偏心滑轮",
    "serrated_broadhead_rig": "锯齿宽头箭簇组件",
    "weighted_balance_flutes": "配重平衡凹槽",
    "clockwork_bolt_feeder": "发条弩箭供弹器",
    "aether_condenser_ring": "以太凝缩环",
    "voltaic_amplifier_coil": "伏打增幅线圈",
    "chronometer_focus_array": "精密计时聚焦阵列",
    "insulated_brass_grip": "绝缘黄铜握把",
    "fullered_executioner_edge": "血槽处决锋刃",
    "vibro_oscillator_core": "高频振动核心",
    "kinetic_siphon_hilt": "动能虹吸剑柄",
    "blood_grooved_wrap": "血槽防滑缠带",
    "thermite_edge_filament": "铝热刃口灯丝",
    "hume_etched_ward_polish": "休谟蚀刻防护抛光",
    "duelist_knuckle_guard": "决斗者指节护弓",
    "spiked_parry_crossguard": "带刺格挡十字护手",
    "brass_gyro_counterguard": "黄铜陀螺反击护手",
    "reactive_thorn_studs": "反应式荆棘铆钉",
    "riveted_boiler_plate": "铆接锅炉装甲板",
    "hume_baffle_laminate": "休谟阻隔层压板",
    "kinetic_gel_padding": "动能凝胶衬垫",
    "aetheric_silk_underweave": "以太丝绸内衬",
    "coolant_mesh_liner": "冷却网眼内衬",
    "adrenal_kill_stim": "肾上腺素猎杀刺激剂",
    "aether_capacitor_pack": "以太电容背包",
    "auto_polarizing_visor": "自动偏光面罩",
    "rebreather_scrubber_pod": "循环呼吸净化舱",
    "magnetic_grip_actuators": "磁力握持作动器",
    "weighted_knuckle_inserts": "配重指节嵌件",
    "pneumatic_stride_dampeners": "气动步态减震器",
    "mag_lock_anchor_soles": "磁锁锚定鞋底",
    "shock_bulwark_emitter": "冲击壁垒发射器",
}

MOUNT_GROUP_LABELS = {
    "muzzle": "枪口",
    "optic": "瞄具",
    "underbarrel": "下挂",
    "internals": "机匣内构",
    "emitter": "发射器",
    "limbs_string": "弓臂与弓弦",
    "edge_core": "刃口与核心",
    "grip": "握把",
    "coating": "涂层",
    "guard_hilt": "护手与剑柄",
    "plating": "护板",
    "lining": "内衬",
    "system": "系统",
}

REACTION_LABELS = {
    "conductive_surge": "导电激涌",
    "flash_freeze": "瞬冻",
    "steam_burst": "蒸汽爆发",
    "volatile_ignite": "挥发燃爆",
    "shatter": "碎裂",
}

COMBAT_CAST_MODE_KEYWORDS = {
    "snap": ("瞬发", "速发", "快施", "速脉冲"),
    "standard": ("标准施法", "标准节奏"),
    "overcast": ("过载", "超载", "强效施法", "超频"),
}

ARCANE_ART_LABELS = {
    "conduit": "导流",
    "bastion": "壁垒",
    "bane": "灾厄",
    "noetics": "灵能",
    "calling": "唤灵",
    "flux": "流变",
    "aetherics": "以太力学",
    "stabilizer": "稳压器",
    "corrosive": "蚀刻术",
    "mesmerics": "催眠术",
    "automata": "机关术",
    "chrono_steam": "时计蒸汽",
    "overload": "过载协议",
    "firewall": "防火墙",
    "malware": "恶意程序",
    "neural": "神经入侵",
    "proxies": "代理集群",
    "overclock": "超频协议",
}

METAMAGIC_RUNE_LABELS = {
    "vampiric": "吸血之触",
    "sundering": "破甲",
    "empowered": "强效",
    "quickened": "迅捷",
    "twinned": "孪生",
    "cleansing": "净化",
    "lingering": "延绵",
    "warded": "护盾",
    "decoy": "镜像幻影",
    "catalytic": "催化",
    "seeking": "寻踪",
}

CAST_MODE_LABELS = {
    "snap": "瞬发",
    "standard": "标准",
    "overcast": "过载",
    "quick_pulse": "速脉冲",
    "overdrive": "超频共振",
    "cast_mode_label": "施法模式",
    "resonance_tempo_label": "共振节奏",
    "locked_standard": "锁定为标准模式",
}

OOC_MAGIC_MESSAGES = {
    "not_found": "未找到法术定义。",
    "not_learned": "你尚未习得该法术。",
    "ultimate_combat_only": "招牌终结技需要战斗共振，无法在非战斗状态下施放。",
    "pact_combat_only": "实体契约召唤仅限于战斗遭遇中使用。",
    "basic_combat_only": "基础共振打击仅限战斗中使用。",
    "mp_full": "你的法力储备已达上限。",
    "meditation_cooldown": "奥术冥想需要一段恢复时间后才能再次引导。",
    "scan_already_active": "共振扫描已处于预备激活状态。",
    "insufficient_mp": "法力不足，无法施放该法术。",
    "cast_success": "施放了 {spell}。",
    "cast_blocked": "当前无法施放。",
}

ANOMALOUS_MAGIC_LABELS = {
    "attr_holy": "圣洁",
    "attr_dark": "深渊",
    "attr_psychic": "认知",
    "break_holy": "圣化净除",
    "break_dark": "深渊蚀日",
    "break_psychic": "认知裂解",
    "keystone_holy": "大驱魔封印",
    "keystone_dark": "暗影饥渴",
    "keystone_psychic": "认知崩塌",
    "medium_ordnance_imbued": "附魔 [{turns}回合]",
    "medium_somatic_overdrive": "超频体态 [{turns}回合]",
    "medium_resonance_focus": "聚能 [{stacks}/3]",
    "medium_resonance_scan_active": "共振扫描激活",
    "scan_revealed": "共振扫描暴露了隐藏弱点：{weaknesses}。",
    "scan_primed": "共振扫描已预备，将在下次异常遭遇中生效。",
    "reattune_title": "旧版觉醒重调谐",
    "reattune_button": "重调谐觉醒属性",
    "reattune_confirm": "确认重调谐",
    "reattune_success": "觉醒属性已重调谐为 {attribute}。",
    "boss_overcast_telegraph": "过载施法蓄力中",
    "overcast_interrupted": "过载施法被打断！",
}

CONSUMABLE_VERB_KEYWORDS = {
    "share": ("分享", "共享", "分着吃", "分着喝", "请喝", "请吃", "敬酒", "干杯", "分一份"),
    "coat": ("涂抹", "淬毒", "涂油", "涂层", "附涂", "给武器涂"),
    "dose": ("下药", "掺入", "偷偷加入", "迷晕", "暗中下药", "投药"),
    "throw": ("投掷", "扔出", "抛掷", "引爆", "丢出", "扔烟雾弹"),
    "eat_drink": ("吃", "喝", "啜饮", "咀嚼", "咬一口", "品尝", "进食", "畅饮", "吞服", "干掉"),
    "use": ("使用", "服用", "饮下", "注射", "吞服"),
}

CONSUMABLE_SLOT_LABELS = {
    "meal": "餐食",
    "drink": "饮品",
    "elixir": "灵药",
    "coating": "涂层",
    "narrative": "氛围",
    "ooc_prep": "非战斗准备",
    "quick_belt": "快捷腰带",
}

CONSUMABLE_SUBROLE_LABELS = {
    "recovery": "恢复",
    "hybrid_recovery": "双重恢复",
    "remedy": "解毒剂",
    "offense": "进攻",
    "defense": "防御",
    "mobility": "机动",
    "precision": "精准",
    "barrier": "护盾",
    "sustain": "持续恢复",
    "ward": "元素抗性",
    "mental_ward": "精神抗性",
    "stealth": "潜行",
    "coating": "涂层",
    "weapon_coating": "武器涂层",
    "aoe_damage": "范围爆破",
    "single_damage": "单体打击",
    "aoe_cc": "干扰控制",
    "stealth_escape": "烟雾脱身",
    "covert": "隐蔽",
    "nsfw_narrative": "亲密",
    "vitality": "丰盛餐点",
    "morale": "舒心甜点",
    "agility": "精致轻食",
    "endurance": "干粮补给",
    "luxury": "珍馐盛宴",
    "focus": "提神饮品",
    "calm": "草药茶饮",
    "refresh": "冰爽饮品",
    "comfort": "暖心热饮",
    "alcohol": "酒类",
    "ceremonial": "仪式灵饮",
}

CONSUMABLE_THERMAL_LABELS = {
    "warming": "暖身",
    "cooling": "清凉",
    "drying": "干爽",
}

CONSUMABLE_STATUS_LABELS = {
    "well_fed": "饱足",
    "refreshed": "神清气爽",
    "focused": "专注",
    "tipsy": "微醺",
    "drunk": "醉酒",
    "drowsy": "昏沉",
    "loosened": "吐露心声",
    "scent_masked": "气味掩蔽",
    "pheromone_aura": "费洛蒙光环",
    "relaxed_and_warm": "舒缓暖意",
    "aroused": "情动",
    "asleep": "沉睡",
}

CONSUMABLE_FEEDBACK_TEMPLATES = {
    "combat_ooc_only": "食物与饮品只能在战斗外享用。",
    "share_success": "与{target}分享了{item}。",
    "share_loved": "与{target}分享了{item}——对方非常喜欢！",
    "share_declined": "你享用了{item}，而{target}礼貌地谢绝了。",
    "share_cap_reached": "与{target}分享了{item}（你感到精神焕发）。",
    "slot_replaced": "已用{next}替换{prev}。",
    "covert_dose_success": "悄无声息地将{item}掺给了{target}。",
    "covert_dose_failed": "{target}发现你试图偷下{item}！",
    "sobered_up": "驱散了醉意，恢复了清醒。",
    "study_shield_absorbed": "{drink}为你抵挡了学习疲劳。",
}

CORE_ATTRIBUTE_LABELS = {
    "core_attributes": "核心属性",
    "group_body": "体魄",
    "group_mind": "心智",
    "group_fate": "命数",
    "STR": "力量",
    "AGI": "敏捷",
    "END": "体质",
    "INT": "智力",
    "PER": "感知",
    "CHA": "魅力",
    "LUK": "幸运",
    "apex_badge": "巅峰",
    "retrain_attributes": "重修属性",
    "threat_gap_formidable": "强敌",
    "threat_gap_overwhelming": "压倒性",
    "level_up_title": "等级提升！",
    "apex_eligible": "11阶巅峰已解锁！"
}

APTITUDE_BUILD_LABELS = {
    "generalist": "全能者",
    "vanguard": "先锋",
    "duelist": "决斗家",
    "sentinel": "哨兵",
    "warlord": "战帅",
    "battlemage": "战法师",
    "brawler": "斗士",
    "skirmisher": "散兵",
    "scout": "斥候",
    "swashbuckler": "侠客",
    "spellblade": "魔剑士",
    "trickster": "诡诈师",
    "warden": "守望者",
    "anchor": "砥柱",
    "bastion_scholar": "壁垒学者",
    "survivor": "幸存者",
    "strategist": "谋略家",
    "diplomat": "外交官",
    "prodigy": "奇才",
    "envoy": "使节",
    "opportunist": "投机者",
    "charmer": "魅力大师",
    "apex_str": "泰坦",
    "apex_agi": "幻影",
    "apex_end": "不屈之躯",
    "apex_int": "至高智脑",
    "apex_per": "鹰眼死神",
    "apex_cha": "统御君主",
    "apex_luk": "天命眷顾"
}

ATTRIBUTE_ALLOCATION_MESSAGES = {
    "apex_confirm_required": "11阶巅峰飞升需要明确确认。",
    "apex_level_locked": "11阶巅峰飞升需要达到 {min_level} 级或更高。",
    "apex_insufficient_points": "11阶巅峰飞升需要 {cost} 点未分配属性点。",
    "apex_already_claimed": "该角色唯一的 11 阶巅峰名额已被其他属性占用。",
    "in_combat_sim": "战斗模拟室中无法重修属性。",
    "in_desire_room": "欲望之室中无法重修属性。",
    "in_combat": "战斗中无法重修属性。",
    "not_in_safe_hub": "仅可在安全据点（住所、诊所、神社、道场、辅导室或阵营总部）重修属性。",
    "insufficient_gold": "金币不足（需要 {gold}G）。"
}

ATTRIBUTE_BREAKPOINT_LABELS = {
    "str_4": {
        "title": "稳固握持",
        "combat": "+5% 失衡削减与 +5 负重格。",
        "non_combat": "+5 负重格及 +1 运动/体育检定优势。"
    },
    "str_7": {
        "title": "粉碎之力",
        "combat": "+10% 重型武器伤害与 +10% 击倒抗性。",
        "non_combat": "-15% 体力疲劳及 +1 大胆/运动社检定优势。"
    },
    "str_10": {
        "title": "主宰之躯",
        "combat": "+10% 重武器/徒手破甲与 +15% 失衡抗性。",
        "non_combat": "+10 负重格、体力劳作毫不费力及 +1 体魄威慑优势。"
    },
    "str_11": {
        "title": "泰坦",
        "combat": "+15% 破甲、暴击必致失衡，+2 威吓与大胆检定优势。",
        "non_combat": "主宰体能对抗，+2 运动/大胆/威吓检定优势。"
    },
    "agi_4": {
        "title": "疾步",
        "combat": "+6 先攻与 +4 闪避。",
        "non_combat": "-4 潜行噪音及 +1 灵巧接话/时机检定优势。"
    },
    "agi_7": {
        "title": "残影",
        "combat": "8% 副手追击几率与 +10 潜行。",
        "non_combat": "+10 潜行及 +1 脱身/规避宵禁/逃跑检定优势。"
    },
    "agi_10": {
        "title": "滑流",
        "combat": "+12 先攻与 +10% 首次闪避反击暴击。",
        "non_combat": "闲聊社交精力消耗 -10% 且精准把握时机。"
    },
    "agi_11": {
        "title": "幻影",
        "combat": "首回合 +35 先攻、+10 闪避、15% 副手追击及 +2 潜行/逃跑优势。",
        "non_combat": "轻松抽身尴尬场面及 +2 潜行/宵禁/脱身优势。"
    },
    "end_4": {
        "title": "铁肺",
        "combat": "+2 物理减伤与 +10% 险境抗性。",
        "non_combat": "学习疲劳时长 -25%、惩罚上限 -6、天气不适 -25%。"
    },
    "end_7": {
        "title": "回气重振",
        "combat": "生命恢复保底 4（体质>6 每点 +1），学习疲劳减益 -3%。",
        "non_combat": "学习疲劳时长 -50%、惩罚上限 -4 及 +1 镇定/回绝优势。"
    },
    "end_10": {
        "title": "壁垒",
        "combat": "+10% 眩晕与击倒抗性，所受伤害 -5%。",
        "non_combat": "免疫学习倦怠且社交精力 +15。"
    },
    "end_11": {
        "title": "不屈之躯",
        "combat": "每场战斗一次坚毅（+6 减伤），免疫恶劣天气，学习疲劳 -50%。",
        "non_combat": "免疫天气与学习疲劳，社交精力 +25，+2 镇定/抗胁迫优势。"
    },
    "int_4": {
        "title": "锐意专注",
        "combat": "+1 魔力恢复与 +5% 法术及状态效力。",
        "non_combat": "学业学习收益 +10%。"
    },
    "int_7": {
        "title": "洞悉明察",
        "combat": "法术魔力消耗 -1，+1 线索/研究/考试检定优势。",
        "non_combat": "学习效率加成及 +1 线索/研究/考试检定优势。"
    },
    "int_10": {
        "title": "奥术宗师",
        "combat": "+8% 法术暴击与 +20% 元素反应爆发。",
        "non_combat": "学业学习收益 +20% 且调查获得额外洞察。"
    },
    "int_11": {
        "title": "至高智脑",
        "combat": "法术消耗 -15%、法术与状态效力 +15%、魔法减伤 +10%，+2 学术/线索优势。",
        "non_combat": "自动识破矛盾、考试精通及 +2 学术/辩论/线索优势。"
    },
    "per_4": {
        "title": "锐眼",
        "combat": "+4 命中与 +5% 暴击伤害。",
        "non_combat": "+1 细节观察与调查检定优势。"
    },
    "per_7": {
        "title": "解析目光",
        "combat": "自动揭示档案一阶信息与 1 项弱点，+5% 破甲。",
        "non_combat": "自动揭示档案一阶信息及 +1 识破谎言/拆穿虚张声势优势。"
    },
    "per_10": {
        "title": "鹰视",
        "combat": "+10% 破甲、+10% 暴击伤害，免疫致盲擦伤。",
        "non_combat": "提前察觉情绪转变及 +1 气氛/意图识读优势。"
    },
    "per_11": {
        "title": "鹰眼死神",
        "combat": "自动扫描全部弱点、+15% 暴击伤害、+10% 破甲，+2 感知/识谎优势。",
        "non_combat": "被动识破隐藏体型与真实动机，+2 感知/读心/识谎优势。"
    },
    "cha_4": {
        "title": "振奋之声",
        "combat": "同伴攻击 +5%（独行时交涉 +4%）。",
        "non_combat": "每日同行好感 +1 及商店 5% 折扣。"
    },
    "cha_7": {
        "title": "信赖领袖",
        "combat": "同伴命中 +6、协同伤害 +10%（独行时士气抗性 +10%）。",
        "non_combat": "社交精力消耗 -10% 及 +1 说服/魅惑/欺瞒优势。"
    },
    "cha_10": {
        "title": "威严气场",
        "combat": "交涉难度 -1 及商店 8% 折扣。",
        "non_combat": "商店 8% 折扣及领导/冰释前嫌检定难度 -1。"
    },
    "cha_11": {
        "title": "统御君主",
        "combat": "同伴攻击 +15%、协同上限 +1、最高交涉阶位、15% 折扣及 +2 社交优势。",
        "non_combat": "15% 折扣、社交消耗 -20%、人群亲和及 +2 社交/领导优势。"
    },
    "luk_4": {
        "title": "吉星高照",
        "combat": "+4% 暴击率与 +10% 精良战利品权重。",
        "non_combat": "稀有发现加成 +5%。"
    },
    "luk_7": {
        "title": "鸿运齐天",
        "combat": "每场战斗一次奇缘救急。",
        "non_combat": "非战斗大失败风险 -15%，兼职薪酬 +10%。"
    },
    "luk_10": {
        "title": "福星高照",
        "combat": "+6% 暴击率与 +20% 稀有战利品权重。",
        "non_combat": "稀有发现加成 +15% 并化解尴尬失误。"
    },
    "luk_11": {
        "title": "天命眷顾",
        "combat": "每场战斗一次天命奇迹，+25% 神话战利品权重，+2 幸运/万用牌优势。",
        "non_combat": "50% 及以上胜率零大失败，稀有发现 +25%，+2 幸运/万用牌优势。"
    }
}

EDGE_HINT_LABELS = {
    "overwhelming_edge": "明显优势",
    "overwhelming_edge_tooltip": "易于看穿 — 明显优势",
    "clear_edge": "有利开局",
    "clear_edge_tooltip": "有利开局",
    "even_match": "势均力敌",
    "even_match_tooltip": "势均力敌",
    "uphill": "沉着对手",
    "uphill_tooltip": "沉着对手 — 建立好感或寻找筹码",
    "formidable": "深不可测",
    "formidable_tooltip": "深不可测 — 极难看穿",
}

DOSSIER_STAGE_LABELS = {
    "stage_0": "陌生人 · 未识破",
    "stage_1": "阶段 1 · 初窥",
    "stage_2": "阶段 2 · 知根知底",
    "stature_label": "气度 / 威望",
    "debug_unmasked_badge": "调试 · 已揭晓",
    "stature_untested": "初出茅庐",
    "stature_seasoned": "历练老道",
    "stature_veteran": "身经百战",
    "stature_formidable": "威势逼人",
    "stature_legendary": "传奇人物",
    "stature_mythic": "神话存在",
}

MERCHANT_V2_TEXT = {
    "tier_local": "地方小店",
    "tier_town": "城镇商铺",
    "tier_master": "大师名店",
    "rank_newcomer": "初来乍到",
    "rank_regular": "常客",
    "rank_valued_patron": "尊贵熟客",
    "rank_vip": "贵宾",
    "haggle_crit_success": "精彩的讨价还价！店员爽快答应今天给出大幅折扣。",
    "haggle_success": "言之有理——店员同意今天在柜台为你减价。",
    "haggle_pyrrhic": "勉强让步——这是今天最后的报价了。",
    "haggle_fail": "店员礼貌地摇摇头，坚持原本的标价。",
    "haggle_crit_fail": "你压价过头了——这个柜台今天的议价到此为止。",
    "haggle_locked_today": "今天该柜台的讨价还价已经关闭。",
    "haggle_no_attempts": "今天的议价次数已经用完。",
    "cursed_relic_refused": "本柜台不收购尚未净化的诅咒遗物。",
    "cursed_relic_hint": "请先在工坊或神龛净化，或前往黑市、教团、灵界奇物摊出手。",
    "spellbook_already_learned": "你已经学会了这个法术或图纸。",
    "spellbook_known_badge": "✓ 已掌握",
    "closed_off_hours": "该柜台目前尚未营业（{hours}）。",
    "closed_no_staff": "此时柜台无人值守。",
    "closed_read_only_notice": "柜台已打烊——正在浏览营业时间与周边街区商铺。",
    "closed_mutating_rejected": "这家商铺柜台目前已经打烊。",
    "rumor_deprecated": "商铺传闻现已改为直接在场景中与商人 NPC 对话打听。",
    "best_buyer_weaponsmith": "武器匠",
    "best_buyer_armorer": "护甲匠",
    "best_buyer_clothier": "裁缝铺",
    "best_buyer_jeweler": "饰品商",
    "best_buyer_apothecary": "药剂师",
    "best_buyer_arcanist": "奥术师",
    "best_buyer_general": "杂货商",
    "best_buyer_pays_bonus": "{craft}对此出价更高",
    "best_buyer_nearby_shop": "可前往 {shop}（{craft}）",
    "talk_to_clerk_button": "与 {clerk} 交谈",
    "talk_to_clerk_prompt": "与 {clerk} 聊聊货品、本地近况或新鲜事。",
    "social_hint_like": "符合 {name} 的喜好",
    "social_hint_outfit_match": "👗 穿搭契合：{name}",
    "tactical_effective_vs": "🎯 克制 {species}",
    "back_room_locked": "需要老主顾等级：{rank}",
    "greeting_weather_cold": "快进屋避避严寒——保暖装备和热饮都摆在最前面。",
    "greeting_weather_rain": "在门口抖落雨水吧！我们把干爽衣物和雨具摆到前排柜台了。",
    "greeting_weather_heat": "外面酷热难耐——快进阴凉处挑些防暑补给吧。",
    "greeting_festival": "今天节日气氛正浓！趁着还没卖完，快看看我们的节庆精选。",
    "greeting_world_event": "近来街区不太平静——我们把应急物资都备齐放在手边了。",
    "greeting_vip": "欢迎回来，尊贵的熟客——里间最上乘的藏品随时供您挑选。",
    "greeting_valued_patron": "总能见到老朋友真好——随便逛逛，有合眼缘的尽管开口。",
    "greeting_regular_warm": "很高兴又见到你！今天货架刚整理得焕然一新。",
    "greeting_arch_weapons": "刀剑都已磨利上架——慢慢挑一把顺手的兵器吧。",
    "greeting_arch_armor": "厚实护甲和贴身防具都在架上——确保你平安走出店门。",
    "greeting_arch_potion": "新鲜药水、解毒剂和战地补剂都贴好标签放在柜台上了。",
    "greeting_arch_magic": "符箓、护符与附魔奇物在架上微光流转——请仔细挑选。",
    "greeting_arch_spellbook": "静谧书架上摆满秘典、魔导书与图纸——挑你还没学会的吧。",
    "greeting_arch_food": "刚出锅的热食与可口干粮都在这儿了。",
    "greeting_arch_cafe": "请坐——现磨咖啡、清香茗茶和热酥点都已备好。",
    "greeting_arch_tavern": "来炉火旁坐坐——热菜与自酿美酒正等着呢。",
    "greeting_arch_clothes": "新款剪裁、日常穿搭与耐穿鞋履都已熨烫陈列好了。",
    "greeting_arch_accessories": "玻璃展柜擦得锃亮——细看看我们的挂坠、眼镜和纪念品吧。",
    "greeting_arch_gift": "想找份贴心礼物吗？这里有包装妥当的心意好礼。",
    "greeting_arch_adult": "天鹅绒帘幕后私密安稳——请按自己的节奏挑选贴身臻品。",
    "greeting_arch_school": "上课用品、社团装备和校园日常都整齐摆在这里。",
    "greeting_arch_convenience": "货架刚刚补满——零食、饮料和雨天急用小物随时来拿。",
    "greeting_arch_spirit": "灯笼微光映着灵韵器物——请在此圣地循礼交易。",
    "greeting_arch_quartermaster": "物资柜已为认证成员解锁——请检阅你的补给货架。",
    "greeting_arch_roamer": "刚拉来一车新货——趁我还没赶往下一站前快来看看。",
    "greeting_arch_default": "欢迎光临——请慢慢逛逛今天的货架。",
}
