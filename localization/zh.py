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
    "上前交谈", "走近交谈", "打招呼", "询问", "走近并交谈", "商讨", "拜访", "搭话"
)

MOVEMENT_PREFIXES = (
    "前往", "去往", "走进", "进入", "动身前往", "返回", "穿过", "深入", "下到"
)


REALTY_LABELS = {
    "app_name": "房产与地契",
    "app_sub": "安全屋与备用钥匙",
    "tab_owned": "我的居所",
    "tab_market": "房产挂牌",
    "badge_starter": "初始宿舍",
    "badge_owned": "私人房产",
    "badge_for_sale": "待售",
    "primary_home": "主要居所",
    "set_primary": "设为主宅",
    "buy_deed": "购买地契",
    "deed_owned": "已拥有",
    "give_spare_key": "赠送钥匙",
    "revoke_key": "收回钥匙",
    "spare_keys_label": "备用钥匙持有人",
    "starter_spare_key_note": "阵营分配宿舍会随转职迁移。购买永久房契后可向亲密联系人赠送备用钥匙。",
    "no_deeds_owned": "尚未拥有任何永久房产地契。",
    "no_eligible_contacts": "好感度达到 70+ 或建立恋人关系后可赠送备用钥匙。",
    "purchased_ok": "成功购入房产地契！",
    "purchase_failed": "购房失败。",
    "primary_updated": "主要居所已更新。",
    "key_granted": "已赠送备用钥匙！",
    "key_revoked": "已收回备用钥匙。",
}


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
    "main_objective": "核心主目标",
    "optional_routes": "可选战术路线",
    "peak_chapter": "高潮大场面",
    "chronicle_tapestry": "纪年史挂毯",
    "fallen_world_ch11": "沦陷世界 — 第11章抵抗军尾声",
    "peak_scar": "高潮创痕",
    "liberation_op": "光复行动",
    "optional_aid": "战术援助",
    "optional_bypass": "潜入绕行",
    "optional_alternative": "替代路线",
    "optional_threatened": "危机营救 / 撤离",
    "optional_effect_aid": "削弱决战防线",
    "optional_effect_bypass": "跳过外围阶段",
    "optional_effect_alternative": "竞争派系方案",
    "optional_effect_threatened": "危机营救",
    "bonus_claimed": "奖励已领取",
    "failed_route": "路线失败",
    "locked_out": "已封锁",
    "fallen_world_epilogue": "沦陷世界 — 抵抗军尾声",
    "base_reward_note": "基础达成奖励",
    "threat_clock": "威胁时钟",
    "threat_paused": "已暂停（决战）",
    "threat_dormant": "章节未触发前暂不计时",
    "threat_reinforced": "敌方增援",
    "threat_pushed_back": "威胁已延缓 (-1)",
    "threat_scar_pending": "章节创痕风险",
    "clue_sources": "线索途径",
    "source_open": "可查探",
    "source_burned": "已失手",
    "source_cold": "已中断",
    "source_claimed": "已获取",
    "source_bonus": "额外线索",
    "stage_short": "阶段",
    "aid_active": "援助已激活",
    "shortcut_active": "捷径已开启",
    "bypassed": "已绕过",
    "quest_travel_to": "前往{dest}",
    "quest_wrap_up_and_head_to": "结束与{npc}的交谈，前往{dest}",
}

PACT_UI_LABELS = {
    "title": "异界契约与恶魔盟约",
    "subtitle": "零魔耗契约 • 鲜血与供奉账册",
    "tab_active": "当前盟约",
    "tab_discover": "寻访与相性审定",
    "tab_compendium": "契约主图鉴",
    "slots_label": "契约槽位",
    "remote_ready": "可进行远程通灵仪式",
    "remote_blocked": "需脱离战斗并身处圣所或安全居所",
    "appraisal_favored": "眷顾（0.65倍代价 • 直开二/三阶）",
    "appraisal_neutral": "中立（1.0倍标准条款）",
    "appraisal_disdained": "厌弃（1.50倍代价 • 封锁三阶）",
    "sign_btn": "缔结盟约",
    "upgrade_btn": "深化位阶",
    "feed_btn": "通灵供奉 / 偿清血债",
    "sever_scrub_btn": "医疗 / 神社净除",
    "sever_exorcism_btn": "迎战显化体（驱魔断契）",
    "pact_bound_badge": "[契约绑定]",
    "lethal_overdraw": "致命透支（欠下血债）",
    "breach_stage_1": "神明震怒 — 24小时血债追索",
    "breach_stage_2": "暴烈断契 — 灵魂创痕",
    "contracted_badge": "已缔约",
    "currently_bound": "契约中",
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

CROWD_DENSITY_LABELS = {
    "quiet": "冷清",
    "moderate": "适中",
    "bustling": "热闹",
    "packed": "拥挤",
    "crowd_label": "人潮",
    "nearby_bystanders": "周围路人"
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
    "night_market_wing_selector": "选择鬼市四翼摊位…",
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

EXCITEMENT_UI_LABELS = {
    "sensitive_spot": "敏感点",
    "bonus": "加成！",
    "mutual_climax": "一同迎来了极致的高潮！",
    "partner_climax": "双方同时到达了高潮！",
    "shared_climax": "双方共同到达高潮！",
    "premature_exhaustion": "体力不支：在伴侣得到满足前已力竭！",
    "partner_demand_warning": "伴侣尚未满足，强烈要求继续！",
    "hypersensitive_recoil": "高度敏感的退缩反应！",
    "turn_off_recoil": "踩雷退缩：伴侣因抗拒的举动而退开。",
    "turn_off_terminated": "触及雷区底线：亲密互动已中止。",
}

ROOM_ANCHOR_LABELS = {
    "room_anchors": "室内锚点",
    "focal_point_label": "当前位置",
    "talking_with": "正在与{names}交谈",
    "cover_heavy": "重型掩体",
    "cover_light": "轻型掩体",
    "hiding_spot": "隐蔽点",
    "in_cover": "掩护中",
    "searched": "已搜查",
    "looted": "已搜刮",
    "disturbed": "有动静",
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
