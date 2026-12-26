"""Which ingredient of the nutrition table a name means.

Gemini is asked to copy the table's keys. When it writes another name of the same food instead (皮蛋, preserved egg or
'century_egg = 皮蛋' for century_egg), a name that is not understood would leave the food out of the total.
"""
import re

from src.portion.nutrition_model import DEFAULT_COMPONENTS, INGREDIENTS

# Other names of what the table holds. A name that can mean two foods stays out (排骨 is ribs in a soup but a chop on
# rice, a meatball may be beef): a wrong match would count calories that the photo does not show.
SAME_FOOD = {
    # Rice, noodles, bread
    'cooked_rice': 'rice white_rice steamed_rice plain_rice 飯 米飯 白米飯',
    'brown_rice': 'purple_rice 糙米 紫米',
    'congee': 'porridge rice_porridge rice_congee 稀飯 白粥',
    'noodles': 'wheat_noodles egg_noodles yellow_noodles 麵 油麵',
    'instant_noodles': 'instant_ramen',
    'rice_noodles': 'rice_vermicelli rice_sticks',
    'flat_rice_noodles': 'ban_tiao pho_noodles ho_fun 板條 粿條',
    'glass_noodles': 'cellophane_noodles mung_bean_noodles bean_thread_noodles 粉絲',
    'udon': 'udon_noodles',
    'pasta': 'spaghetti macaroni penne 通心粉 筆管麵',
    'rice_cake': 'nian_gao tteok',
    'dumplings': 'boiled_dumplings jiaozi 餃子',
    'potsticker': 'pork_potstickers pan_fried_dumplings gyoza 鍋貼 煎餃',
    'wonton': '雲吞 扁食',
    'xiaolongbao': 'soup_dumplings 小籠湯包 湯包',
    'shumai': 'siu_mai shaomai',
    'zongzi': 'sticky_rice_dumpling 粽子',
    'chive_box': 'chive_pocket',
    'steamed_bun': 'mantou plain_steamed_bun',
    'meat_bun': 'pork_bun steamed_pork_bun 肉包子',
    'meatball_bawan': 'ba_wan',
    'pancake_skin': 'egg_pancake_wrapper egg_pancake_skin',
    'scallion_pancake': 'green_onion_pancake',
    'radish_cake': 'turnip_cake daikon_cake 菜頭粿',
    'youtiao': 'fried_dough_stick chinese_cruller',
    'toast': 'white_bread sliced_bread sandwich_bread toast_bread white_toast_bread 土司 白吐司',
    'burger_bun': 'hamburger_bun',
    'tortilla': 'flour_tortilla 捲餅皮',
    'rice_ball': 'sticky_rice_roll fan_tuan',
    'onigiri': 'triangle_rice_ball 御飯糰',
    'french_fries': 'fries hash_brown potato_fries',
    'potato_chips': 'potato_crisps 薯片',
    'cookies': 'biscuits crackers',
    # Eggs, tofu, beans
    'egg': 'chicken_egg fried_egg boiled_egg hard_boiled_egg soft_boiled_egg poached_egg scrambled_egg '
           '雞蛋 荷包蛋 煎蛋 水煮蛋 炒蛋 太陽蛋 蛋花',
    'braised_egg': 'soy_egg soy_sauce_egg soy_braised_egg marinated_egg',
    'century_egg': 'preserved_egg preserved_duck_egg thousand_year_egg thousand_year_old_egg hundred_year_egg pidan '
                   '松花蛋',
    'tofu': 'bean_curd firm_tofu 板豆腐 傳統豆腐',
    'dried_tofu': 'pressed_tofu dried_bean_curd 豆乾',
    'fried_tofu': 'tofu_puffs fried_tofu_puffs deep_fried_tofu',
    'fried_tofu_skin': '炸豆皮',
    'baiye_tofu': '百頁 百葉豆腐',
    'douhua': 'tofu_pudding 豆腐花',
    'soy_milk': 'soymilk soybean_milk',
    'red_beans': 'adzuki_beans azuki_beans',
    'job_tears': 'jobs_tears coix_seeds',
    'green_beans': 'string_beans french_beans 敏豆',
    'long_beans': 'yardlong_beans 豇豆 菜豆',
    'green_peas': 'peas 青豆 青豆仁',
    'sugar_snap_peas': 'snap_peas 甜豌豆',
    # Meat
    'chicken_thigh': 'chicken_leg chicken_drumstick drumstick 雞腿',
    'chicken_breast': '雞胸',
    'chicken_feet': 'chicken_foot chicken_claws phoenix_claws 鳳爪',
    'pork': 'ground_pork 絞肉 豬絞肉 豬肉片 豬肉絲 肉絲',
    'braised_pork_mince': 'braised_minced_pork minced_pork_sauce 滷肉燥 肉臊',
    'pork_loin': 'pork_chop 里肌肉 豬排',
    'pork_belly': 'braised_pork_belly 五花 三層肉 爌肉 控肉 焢肉',
    'pork_lean': 'lean_pork 瘦肉',
    'pork_shoulder': 'pork_collar pork_butt',
    'pork_jowl': 'pork_neck 松阪肉',
    'pork_ribs': 'spare_ribs pork_spare_ribs 小排',
    'pork_knuckle': 'pork_trotter pig_trotter pork_hock pig_feet 豬蹄',
    'pork_intestine': 'pork_large_intestine pig_intestine 肥腸 大腸頭',
    'pork_stomach': 'pig_stomach',
    'pork_liver': 'pig_liver',
    'pork_heart': 'pig_heart',
    'pork_kidney': 'pig_kidney',
    'pork_tongue': 'pig_tongue',
    'pork_ear': 'pig_ear 豬耳',
    'pig_blood': 'pork_blood pig_blood_curd pork_blood_curd',
    'pig_blood_cake': 'pig_blood_rice_cake pork_blood_cake 米血 米血糕',
    'duck_blood': 'duck_blood_curd',
    'char_siu': 'bbq_pork barbecue_pork barbecued_pork 叉燒肉',
    'sausage': 'taiwanese_sausage 台式香腸',
    'hot_dog': 'hotdog frankfurter german_sausage 德國香腸',
    'luncheon_meat': 'spam',
    'burger_patty': 'hamburger_patty beef_patty 漢堡肉',
    'pork_meatball': 'gongwan pork_ball',
    'beef_slices': 'fatty_beef 肥牛 雪花牛 牛五花',
    'beef_brisket': 'stew_beef',
    'beef_steak': 'steak',
    'beef_short_rib': 'short_ribs',
    'beef_tripe': 'tripe',
    'lamb': 'mutton goat 羊肉片',
    'jerky': 'beef_jerky pork_jerky 牛肉乾 豬肉乾',
    # Seafood
    'fish': 'white_fish 魚片',
    'tilapia': 'taiwan_tilapia 鯛魚 鯛魚片 台灣鯛',
    'hairtail': 'cutlassfish beltfish ribbonfish',
    'sea_bass': 'seabass',
    'saury': 'pacific_saury',
    'cod': 'halibut',
    'swordfish': 'marlin',
    'shishamo': 'capelin',
    'spanish_mackerel': '土魠',
    'eel': 'unagi grilled_eel 鰻魚',
    'whitebait': 'shirasu 吻仔魚',
    'dried_small_fish': 'dried_anchovies',
    'shrimp': 'prawns 蝦 蝦子 鮮蝦',
    'squid': 'cuttlefish calamari 墨魚 烏賊',
    'small_squid': '小管 中卷',
    'clam': '蛤蜊 蛤仔',
    'oyster': '牡蠣 鮮蚵',
    'crab_stick': 'imitation_crab surimi_stick 蟹棒 蟹味棒',
    'fish_cake': 'fried_fish_cake',
    'kamaboko': 'fish_cake_slices narutomaki',
    'squid_ball': 'cuttlefish_ball',
    # Vegetables, mushrooms, seaweed
    'leafy_vegetable': 'leafy_greens green_vegetables 青菜 葉菜',
    'gourd_vegetable': 'gourd 瓜類',
    'cabbage': 'green_cabbage white_cabbage 甘藍',
    'red_cabbage': 'purple_cabbage 紫甘藍',
    'napa_cabbage': 'chinese_cabbage 娃娃菜',
    'bok_choy': 'baby_bok_choy shanghai_bok_choy 青梗菜',
    'water_spinach': 'morning_glory kangkong 蕹菜',
    'sweet_potato_leaves': 'sweet_potato_leaf 番薯葉',
    'gai_lan': 'chinese_broccoli chinese_kale 芥蘭',
    'yu_choy': 'choy_sum rapeseed_greens',
    'amaranth': 'amaranth_greens',
    'mountain_fern': 'birds_nest_fern',
    'iceberg_lettuce': 'lettuce',
    'leaf_lettuce': 'romaine romaine_lettuce green_leaf_lettuce a菜',
    'garlic_chives': 'chives chinese_chives',
    'pea_shoots': 'pea_sprouts 豌豆苗',
    'broccoli': '綠花椰 綠花椰菜 青花椰菜 西蘭花',
    'baby_broccoli': 'broccolini',
    'bean_sprouts': 'mung_bean_sprouts 豆芽 綠豆芽',
    'carrot': '胡蘿蔔 紅蘿蔔絲',
    'daikon': 'radish white_radish daikon_radish 蘿蔔 菜頭',
    'potato': '洋芋',
    'sweet_potato': '番薯 甘薯',
    'chinese_yam': 'nagaimo 淮山',
    'burdock': 'burdock_root',
    'beetroot': 'beet',
    'bamboo_shoot': '筍 筍子',
    'water_bamboo': 'water_bamboo_shoot 筊白筍',
    'corn': 'sweet_corn corn_kernels 玉米粒 甜玉米',
    'tomato': '蕃茄',
    'cherry_tomato': 'grape_tomato 小蕃茄 聖女番茄 聖女小番茄',
    'eggplant': 'aubergine',
    'bell_pepper': 'green_pepper green_bell_pepper sweet_pepper capsicum',
    'cucumber': '黃瓜',
    'luffa': 'loofah sponge_gourd 菜瓜',
    'winter_melon': 'wax_gourd',
    'bitter_melon': 'bitter_gourd',
    'bottle_gourd': 'calabash 蒲瓜 瓠子',
    'zucchini': 'courgette',
    'mushroom': '菇',
    'shiitake': 'shiitake_mushroom',
    'enoki': 'enoki_mushroom',
    'shimeji': 'shimeji_mushroom beech_mushroom 雪白菇',
    'maitake': 'maitake_mushroom',
    'king_oyster_mushroom': 'king_trumpet_mushroom',
    'button_mushroom': 'white_mushroom champignon 蘑菇',
    'wood_ear': 'wood_ear_mushroom wood_ear_fungus black_fungus 黑木耳',
    'white_fungus': 'snow_fungus 銀耳',
    'kelp': 'kombu kelp_knots 昆布 海帶結 海帶絲',
    'wakame': 'wakame_seaweed',
    'nori': 'nori_seaweed dried_seaweed seaweed_sheet 海苔片 海苔絲',
    'scallion': 'green_onion spring_onion 蔥 蔥花 蔥段',
    'garlic': '蒜 蒜頭 蒜末 蒜泥',
    'thai_basil': 'basil 羅勒',
    'cilantro': 'coriander 芫荽',
    'kimchi': '韓式泡菜',
    'pickles': 'pickled_vegetables pickled_cucumber 醬瓜',
    'pickled_mustard': 'pickled_mustard_greens',
    'zha_cai': 'pickled_mustard_stem zhacai',
    # Soups, sauces, spreads
    'clear_broth': 'broth soup_broth bone_broth beef_broth chicken_broth pork_broth clear_soup 高湯 湯頭',
    'thick_soup': 'potage thickened_soup',
    'curry_sauce': 'curry curry_gravy 咖哩 咖哩醬汁',
    'gravy_sauce': 'gravy thick_gravy thickened_gravy thickened_sauce donburi_sauce 勾芡 芡汁 燴汁 丼汁',
    'batter_coating': 'batter breading fried_batter 麵衣',
    'sesame_paste': 'sesame_sauce 麻醬 胡麻醬',
    'cream_sauce': 'white_sauce',
    'pesto': 'pesto_sauce basil_pesto',
    'mayonnaise': 'mayo 美乃滋 美奶滋',
    'butter': 'margarine',
    'cream': 'whipped_cream 奶蓋',
    'condensed_milk': 'sweetened_condensed_milk 煉奶',
    'coconut_milk': 'coconut_cream 椰奶',
    'cheese_slice': 'sliced_cheese',
    # Fruit, drinks, desserts
    'tangerine': 'mandarin mandarin_orange',
    'dragon_fruit': 'dragonfruit pitaya',
    'kiwi': 'kiwifruit kiwi_fruit',
    'guava': '番石榴',
    'melon': 'cantaloupe muskmelon honeydew honeydew_melon',
    'pear': 'asian_pear 梨子',
    'lychee': 'litchi',
    'sugar_apple': 'custard_apple',
    'starfruit': 'star_fruit carambola',
    'jujube': 'indian_jujube taiwan_jujube 棗子',
    'persimmon': 'sweet_persimmon 柿子',
    'macadamia': 'macadamia_nuts',
    'black_sesame': 'black_sesame_seeds',
    'tea': 'unsweetened_tea black_tea green_tea oolong_tea iced_tea 茶 紅茶 綠茶 烏龍茶',
    'black_coffee': 'americano 美式咖啡',
    'milk': 'whole_milk 牛奶 鮮乳',
    'cola': 'coke coca_cola soda soft_drink 汽水 可口可樂',
    'diet_soda': 'diet_coke diet_cola coke_zero 零卡可樂 無糖可樂',
    'cocoa_milk': 'cocoa hot_chocolate',
    'water': 'sparkling_water 開水 白開水 氣泡水',
    'ice': 'crushed_ice shaved_ice 冰 碎冰',
    'yogurt': 'yoghurt',
    'oat_milk': 'oat_drink',
    'tapioca_pearls': 'boba tapioca tapioca_balls pearls 粉圓 波霸',
    'jelly_topping': 'grass_jelly aiyu aiyu_jelly agar_jelly 仙草 愛玉凍',
    'taro_balls': 'sweet_potato_balls',
    'sesame_tangyuan': 'black_sesame_tangyuan',
}
_NOTES = re.compile(r'[（(][^（()）]*[）)]')
_PLURAL = re.compile(r'(?:(?<=[rtv])ies|(?<=[ox])es|(?<=[cs]h)es|(?<![su])s)$')
# How a food is cut, or that it is cooked at all, leaves it the same food; dried, fried or steamed may not.
_CUT = re.compile(r'^(?:(?:cooked|fresh|sliced|shredded|chopped|diced|minced)_)+'
                  r'|_(?:slice|piece|cube|chunk|floret|fillet|meat)$')


def _plain(name):
    """A name without notes, spaces and plural: 'Century Eggs' -> century_egg, '蛋（煎／煮，不含油）' -> 蛋."""
    name = _NOTES.sub('', str(name or '').split('=')[0]).lower()
    name = re.sub(r'[\s_-]+', '_', re.sub("['’]", '', name)).strip('_')
    return _PLURAL.sub(lambda end: 'y' if end[0] == 'ies' else '', name)


def names():
    """Every (name, key) that is understood; the table's own keys come last, so that a key always means itself."""
    for food, (parts, _) in DEFAULT_COMPONENTS.items():
        if len(parts) == 1:
            yield food, parts[0][0]  # a food key where an ingredient key belongs: visible_fried_egg
    for key, (chinese, *_) in INGREDIENTS.items():
        for name in (chinese, *_NOTES.sub('', chinese).split('／'), *SAME_FOOD.get(key, '').split()):
            if name != '燴飯':  # the table's 燴飯／蓋飯醬汁 is only the sauce
                yield name, key
    for key in INGREDIENTS:
        yield key, key


_KEYS = {_plain(name): key for name, key in names()}


def ingredient_key(name):
    """The table's key for a name ('Pork Belly' -> pork_belly, '皮蛋' -> century_egg), or 'other'."""
    name = _plain(name)
    return _KEYS.get(name) or _KEYS.get(_CUT.sub('', name), 'other')
