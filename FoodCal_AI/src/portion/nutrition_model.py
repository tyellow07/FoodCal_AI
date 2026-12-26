"""Rough nutrition per food: visible ingredients x their kcal, plus recipe-based hidden oil and sugar, kept apart.

A food is a list of components (ingredient key, share of the food's weight in percent) and a cooking method.
- Visible energy per 100 g = sum(share x ingredient kcal per 100 g as eaten). Ingredient values come from the TFDA
  food composition database (食品營養成分資料庫, 整合編號 given per row); raw meat and fish are converted to cooked
  weight with an approximate cooking yield.
- Hidden energy per 100 g = cooking-method oil and sugar ranges (from recipes and published notes) x 8.84 kcal/g
  for oil (TFDA M1100101 soybean oil, 884 kcal/100 g) and 3.84 kcal/g for sugar (TFDA N0100301, 384 kcal/100 g).
  It is skipped for ingredients whose TFDA value already includes the cooking (for example braised minced pork),
  so nothing is counted twice. Salt adds sodium, not energy.
- Density per food = sum(share x ingredient density), for converting volume to grams.
- Other nutrients health-minded eaters look at (fibre, sugar, saturated fat, cholesterol, sodium, potassium,
  calcium, iron) come from the same TFDA rows with the same conversions (MICROS). A blank TFDA cell means "not
  analysed", not zero: it is filled only from another TFDA sample of the same food, or with a structural zero
  (animal foods have no dietary fibre, plant foods no cholesterol); otherwise it stays None and the food's amount
  is flagged partial (a lower bound).
- Recipe additions follow the cooking method like hidden energy: oil adds saturated fat (TFDA soybean oil 16.1 g
  per 100 g), added sugar adds sugar, and seasoning adds sodium (SEASONING_SODIUM). Most sodium in a cooked dish
  comes from salt and sauces, so ingredient sodium alone would badly understate it.

- Drinks are components too (tea, milk, creamer milk tea, pearls, ice ...); their sweetness level (全糖 ... 無糖) is
  the "cooking method" and adds sugar per 100 g of the cup, from TFDA measurements of shop drinks.
- A food measured whole or in its peel (shape 'whole') counts edible grams only: WHOLE_REFUSE holds the TFDA refuse
  rate (廢棄率) of each such ingredient.

Hidden energy and the recipe additions are a recipe prior, not something the photo shows; the page shows them apart.
"""
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP

D = Decimal
OIL_KCAL_PER_G = D('8.84')
SUGAR_KCAL_PER_G = D('3.84')
OIL_SAT_FAT_PER_G = D('0.161')  # TFDA M1100101 大豆油：飽和脂肪 16.1 g / 100 g
SALT_SODIUM_MG_PER_G = D('393')  # NaCl 含鈉 22.99 / 58.44 = 39.3%
TFDA = 'https://consumer.fda.gov.tw/Food/TFND.aspx?nodeID=178'
TFDA_OPEN_DATA = 'https://data.gov.tw/dataset/8543'

# key: (name, kcal/100 g as eaten, density g/mL, value already includes cooking, source note)
INGREDIENTS = {
    'cooked_rice': ('白飯', D('183'), D('0.79'), False, 'TFDA A0550601 白飯（熟）；密度：中短粒熟飯 1 杯約 186 g'),
    'noodles': ('麵條（熟／濕）', D('163'), D('0.59'), False, 'TFDA R2001101 衛生油麵（濕麵條）；密度：熟麵 1 杯約 140 g'),
    'instant_noodles': ('泡麵（泡開）', D('189'), D('0.6'), False, 'TFDA R2100201 泡麵 473 kcal（乾）÷ 吸水約 2.5 倍（假設）'),
    'rice_noodles': ('米粉（熟）', D('110'), D('0.6'), False, '假設值：資料庫沒有熟米粉，待補'),
    'leafy_vegetable': ('葉菜類', D('20'), D('0.65'), False, 'TFDA E5600101 蕹菜 22、E5000101 菠菜 18、E3000101 甘藍 24'),
    'gourd_vegetable': ('瓜類蔬菜', D('19'), D('0.9'), False, 'TFDA E6800101 絲瓜（生）19'),
    'pickles': ('醬菜', D('89'), D('0.8'), True, 'TFDA R4401601 醃漬花胡瓜 89、R4400401 花瓜罐頭 89'),
    'egg': ('蛋（煎／煮，不含油）', D('162'), D('0.95'), False, 'TFDA K0123101 荷包蛋（不加油）162'),
    'braised_egg': ('滷蛋', D('178'), D('1.0'), True, 'TFDA K0120102 雞滷蛋（現煮）178'),
    'tofu': ('豆腐', D('88'), D('1.0'), False, 'TFDA R4700901 傳統豆腐 88'),
    'dried_tofu': ('豆干', D('170'), D('1.0'), False, 'TFDA R4700201 豆干絲 170'),
    'chicken': ('雞肉（熟）', D('212'), D('0.85'), False, 'TFDA I0404302 棒棒腿（肉雞，生）159 ÷ 烹調產率約 0.75'),
    'chicken_cutlet': ('雞排肉（熟，不含裹粉）', D('277'), D('0.85'), False, 'TFDA I0404402 雞排（肉雞，生）208 ÷ 約 0.75'),
    'pork': ('豬肉（熟）', D('283'), D('0.85'), False, 'TFDA I03104 豬絞肉平均值（生）212 ÷ 約 0.75；部位不明時用肥瘦平均的絞肉；梅花、五花、瘦肉另有項目'),
    'braised_pork_mince': ('肉燥', D('397'), D('0.95'), True, 'TFDA P1000301 肉燥 397'),
    'beef': ('牛肉（熟，瘦／一般牛肉片）', D('199'), D('0.85'), False, 'TFDA I0108301 牛後腿腱子心（生）139 ÷ 約 0.70'),
    'fish': ('魚肉（熟）', D('149'), D('0.85'), False, 'TFDA J0414201 高麗馬加鰆（生）119 ÷ 約 0.80'),
    'thick_soup': ('羹湯（含肉羹）', D('80'), D('1.05'), True, '假設值：TFDA R5900101 肉羹 247 約佔 1/4，其餘為勾芡湯'),
    'clear_broth': ('清湯', D('9'), D('1.0'), False, 'TFDA I0420601 雞胸骨湯 9'),
    'meatball_bawan': ('肉圓（未炸）', D('136'), D('1.0'), False, 'TFDA R0700101 肉圓（未炸半成品，不加醬料）136'),
    'pancake_skin': ('蛋餅皮', D('231'), D('0.9'), False, 'TFDA R2700301 冷凍蛋餅皮 231'),
    'batter_coating': ('裹粉', D('333'), D('0.6'), False, 'TFDA P1500201 炸雞粉（乾粉）333'),
    # Fruit (raw, edible part)
    'banana': ('香蕉', D('85'), D('0.63'), False, 'TFDA D08001 北蕉平均值 85；密度：USDA 9040 切片 1 杯 150 g'),
    'guava': ('芭樂', D('40'), D('0.7'), False, 'TFDA D15002 芭樂平均值（白肉）40；密度：USDA 9139 1 杯 165 g'),
    'apple': ('蘋果', D('51'), D('0.53'), False, 'TFDA D32004 蘋果平均值（混色，去皮及核）51；密度：USDA 9003 切塊 1 杯 125 g'),
    'orange': ('柳丁／柳橙', D('46'), D('0.76'), False, 'TFDA D36001 甜橙平均值 46；密度：USDA 9200 瓣 1 杯 180 g'),
    'watermelon': ('西瓜', D('33'), D('0.64'), False, 'TFDA D19002 西瓜平均值（紅肉小瓜）33；密度：USDA 9326 切丁 1 杯 152 g'),
    'papaya': ('木瓜', D('38'), D('0.61'), False, 'TFDA D02001 木瓜平均值 38；密度：USDA 9226 切塊 1 杯 145 g'),
    'pineapple': ('鳳梨', D('53'), D('0.7'), False, 'TFDA D11002 鳳梨平均值 53；密度：USDA 9266 切塊 1 杯 165 g'),
    'grapes': ('葡萄', D('64'), D('0.64'), False, 'TFDA D1700201 巨峰葡萄（去皮及籽）64；密度：USDA 9132 1 杯 151 g'),
    'mango': ('芒果', D('50'), D('0.7'), False, 'TFDA D21002 芒果平均值（西洋種，如愛文）50；密度：USDA 9176 切塊 1 杯 165 g'),
    'kiwi': ('奇異果', D('56'), D('0.76'), False, 'TFDA D0500201 奇異果（綠肉）56；密度：USDA 9148 切片 1 杯 180 g'),
    'dragon_fruit': ('火龍果', D('50'), D('0.7'), False, 'TFDA D0700201 紅龍果（紅肉）50；密度：假設值，比照切塊水果'),
    'cherry_tomato': ('小番茄', D('33'), D('0.63'), False, 'TFDA E74004 小番茄平均值（紅色系）33；密度：USDA 11529 小番茄 1 杯 149 g'),
    'tangerine': ('橘子', D('40'), D('0.82'), False, 'TFDA D3400101 椪柑 40；密度：USDA 9218 橘子瓣 1 杯 195 g'),
    'strawberry': ('草莓', D('39'), D('0.61'), False, 'TFDA D1400101 草莓 39；密度：USDA 9316 整顆 1 杯 144 g'),
    # Drinks (added sugar comes from the sweetness method drink_*)
    'tea': ('無糖茶（紅茶、綠茶、烏龍茶）', D('0'), D('1.0'), False, 'TFDA O0700501 紅茶茶湯 0（綠茶、烏龍茶湯也是 0）；密度：USDA 14355 紅茶 1 杯 237 g'),
    'black_coffee': ('黑咖啡（美式，無糖）', D('2'), D('1.0'), False, 'TFDA O0700101 美式咖啡（無糖）2；密度：USDA 14209 咖啡 1 杯 237 g'),
    'milk': ('鮮奶（全脂）', D('63'), D('1.03'), False, 'TFDA L01021 全脂鮮乳平均值 63；密度：USDA 1077 全脂牛奶 1 杯 244 g'),
    'milk_tea': ('奶茶（奶精，未加糖）', D('44'), D('1.02'), False, '組合：茶湯 92% ＋ TFDA P1400202 奶精粉 8%，奶精比例讓脂肪對上 O0701701–O0701901 烏龍奶茶（去冰）實測 2.6–2.9 g；密度：假設值'),
    'fresh_milk_tea': ('鮮奶茶（未加糖）', D('27'), D('1.02'), False, 'TFDA O0701501 鮮奶茶（無糖）27；密度：假設值，介於茶與鮮奶之間'),
    'soy_milk': ('豆漿（無糖）', D('35'), D('1.03'), False, 'TFDA H1150201 豆漿（無糖）35；密度：USDA 16120 豆漿 1 杯 243 g'),
    'tapioca_pearls': ('珍珠（粉圓，煮熟）', D('138'), D('1.05'), False, 'TFDA R4100201 粉圓（未烹調）346 ÷ 2.5（煮熟吸水，假設值）；密度：假設值'),
    'orange_juice': ('柳橙汁（100%）', D('48'), D('1.05'), False, 'TFDA O0100401 柳橙汁（100%）48；密度：USDA 9206 柳橙汁 1 杯 248 g'),
    'cola': ('可樂（含糖汽水）', D('51'), D('1.04'), True, 'TFDA O0600101 可樂 51；密度：USDA 14148 12 fl oz 370 g'),
    'yogurt': ('優格（含糖）', D('97'), D('1.04'), True, 'TFDA L0322101 全脂凝態發酵乳 97；密度：USDA 1116 優格 1 杯 245 g'),
    'ice': ('冰塊', D('0'), D('0.92'), False, '冰（水）沒有熱量；密度：冰 0.917 g/mL'),
    # Bread and breakfast
    'toast': ('吐司', D('289'), D('0.22'), False, 'TFDA Q1000101 土司 289；密度：USDA 18069 白吐司 1 片 29 g ÷ 約 10×11×1.2 cm（尺寸為假設）'),
    'burger_bun': ('漢堡麵包', D('322'), D('0.24'), False, 'TFDA Q1001001 漢堡包 322；密度：USDA 18350 漢堡麵包 1 個 44 g ÷ 約 180 mL（假設）'),
    'croissant': ('可頌', D('452'), D('0.25'), False, 'TFDA Q0700101 可頌 452；密度：假設值'),
    'ham': ('火腿（切片）', D('147'), D('1.05'), False, 'TFDA R5100301 切片火腿（豬肉）147；密度：假設值'),
    'bacon': ('培根', D('372'), D('1.0'), False, 'TFDA R5100801 培根（生）372；密度：假設值'),
    'cheese_slice': ('起司片', D('309'), D('1.1'), False, 'TFDA L0500101 切片乾酪 309；密度：假設值'),
    'chicken_nuggets': ('雞塊', D('228'), D('0.9'), False, 'TFDA R5500201 冷凍雞塊（炸之前）228；密度：假設值'),
    'french_fries': ('薯條／薯餅（炸之前）', D('151'), D('0.45'), False, 'TFDA R4100401 冷凍馬鈴薯條 151，薯餅比照；密度：假設值（堆疊的薯條）'),
    'radish_cake': ('蘿蔔糕', D('111'), D('1.05'), False, 'TFDA Q0100401 冷藏廣式蘿蔔糕 111（煎之前）；密度：假設值'),
    # Meat, seafood, sauces
    'pork_loin': ('豬里肌（熟）', D('283'), D('0.85'), False, 'TFDA I0304101 豬大里肌（生）212 ÷ 烹調產率約 0.75'),
    'pork_belly': ('五花肉（熟）', D('480'), D('0.85'), False, 'TFDA I0308101 豬去皮腹脇肉（生）360 ÷ 約 0.75（沒有扣煎、滷出的油，可能偏高）'),
    'salmon': ('鮭魚（熟）', D('276'), D('0.85'), False, 'TFDA J04024 大西洋鮭魚平均值（去皮，生）221 ÷ 約 0.80'),
    'milkfish': ('虱目魚（熟）', D('224'), D('0.85'), False, 'TFDA J04010 虱目魚平均值（去皮，生）179 ÷ 約 0.80'),
    'shrimp': ('蝦仁（熟）', D('124'), D('0.85'), False, 'TFDA J21009 白對蝦平均值（生）99 ÷ 約 0.80'),
    'squid': ('花枝／魷魚（熟）', D('71'), D('0.85'), False, 'TFDA J35001 真烏賊平均值（生）57 ÷ 約 0.80'),
    'fish_cake': ('甜不辣／黑輪（魚漿炸物）', D('176'), D('1.0'), True, 'TFDA R6700401 天婦羅（魚漿，已炸）176；密度：假設值'),
    'pork_meatball': ('貢丸', D('244'), D('1.0'), False, 'TFDA R5400201 冷凍貢丸 244；密度：假設值'),
    'sausage': ('香腸', D('354'), D('1.0'), False, 'TFDA R5300201 香腸（生）354；密度：假設值'),
    'curry_sauce': ('咖哩醬（不含料）', D('80'), D('1.05'), True, 'TFDA P0200501 咖哩塊 515 × 15.5%（好侍佛蒙特 230 g 一盒配水 1250 mL）；密度：假設值'),
    'gravy_sauce': ('燴飯／蓋飯醬汁（勾芡／丼汁）', D('45'), D('1.05'), True, '水為基底之勾芡醬汁（水＋醬油＋太白粉約 5–8%＋少量糖油），對照 USDA SR Legacy 6119 牛肉肉汁 31 kcal 與勾芡湯汁估算 45 kcal；密度：比照羹湯 1.05'),
    # Vegetables (raw values; cooking oil and salt come from the method)
    'carrot': ('紅蘿蔔', D('39'), D('0.66'), False, 'TFDA E02001 胡蘿蔔平均值 39；密度：USDA 11125 熟胡蘿蔔 1 大匙 9.7 g'),
    'broccoli': ('青花菜（綠花椰）', D('38'), D('0.66'), False, 'TFDA E5800402 青花菜（2021 年）38；密度：USDA 11091 熟青花菜 1/2 杯 78 g'),
    'bean_sprouts': ('豆芽菜', D('24'), D('0.52'), False, 'TFDA E7700701 綠豆芽 24；密度：USDA 11044 熟綠豆芽 1 杯 124 g'),
    'mushroom': ('菇類', D('39'), D('0.61'), False, 'TFDA G08001 香菇 39、G13002 杏鮑菇 41、G1600101 金針菇 37 平均；密度：USDA 11269 熟香菇 1 杯 145 g'),
    'eggplant': ('茄子', D('25'), D('0.42'), False, 'TFDA E7300101 長茄子 25；密度：USDA 11210 熟茄子丁 1 杯 99 g'),
    'corn': ('玉米', D('107'), D('0.63'), False, 'TFDA A0400301 甜玉米 107；密度：USDA 11168 熟玉米粒 1 杯 149 g'),
    'potato': ('馬鈴薯', D('70'), D('0.66'), False, 'TFDA B0700202 馬鈴薯（2022 年）70；密度：USDA 11365 熟馬鈴薯 1/2 杯 78 g'),
    'sweet_potato': ('地瓜', D('121'), D('0.85'), False, 'TFDA B0400601 黃肉甘藷 121（生；烤地瓜失水，可能偏低）；密度：USDA 11508 烤地瓜 1 杯 200 g'),
    'pumpkin': ('南瓜', D('74'), D('0.5'), False, 'TFDA E63001 南瓜平均值 74；密度：USDA 11422 南瓜塊 1 杯 116 g'),
    'onion': ('洋蔥', D('42'), D('0.89'), False, 'TFDA E2400301 黃洋蔥 42；密度：USDA 11283 熟洋蔥 1 杯 210 g'),
    'tomato': ('番茄', D('19'), D('0.76'), False, 'TFDA E74001 大番茄平均值（紅色系）19；密度：USDA 11529 切塊 1 杯 180 g'),
    'kelp': ('海帶', D('19'), D('0.6'), False, 'TFDA F07001 海帶平均值 19；密度：假設值'),
    # Staples
    'brown_rice': ('糙米飯／紫米飯（熟）', D('192'), D('0.82'), False, 'TFDA A05013 糙稉米平均值（生）364 × 41.0/77.8（白米到白飯的碳水比例）；密度：USDA 20041 糙米飯 1 杯 195 g'),
    'dumplings': ('水餃（熟）', D('235'), D('0.7'), False, 'TFDA R2200801 冷凍豬肉熟水餃 235；密度：假設值（盤上的水餃）'),
    'steamed_bun': ('饅頭', D('248'), D('0.4'), False, 'TFDA R2400201 白饅頭 248；密度：假設值'),
    'meat_bun': ('肉包', D('266'), D('0.5'), False, 'TFDA R2300901 冷凍豬肉包子 266；密度：假設值'),
    # Bread, breakfast, spreads and snacks (2026-11-26, second batch)
    'scallion_pancake': ('蔥抓餅／蔥油餅（煎好）', D('305'), D('0.55'), True, 'TFDA R2700101 蔥油餅 305；密度：假設值'),
    'tortilla': ('墨西哥餅皮（捲餅皮）', D('306'), D('0.55'), False, 'TFDA 沒有，用 USDA SR Legacy 18364 麵粉餅皮 306；密度：USDA 7–8 吋一張 49 g，厚度假設 0.3 cm'),
    'bagel': ('貝果', D('264'), D('0.47'), False, 'TFDA 沒有，用 USDA SR Legacy 18001 原味貝果 264；密度：USDA 中型（9.5 cm）105 g，高度假設 3.5 cm'),
    'hot_dog': ('熱狗／德式香腸', D('275'), D('1.0'), False, 'TFDA R5300601 德國香腸 275（R5300501 熱狗 257 相近）；密度：假設值'),
    'burger_patty': ('漢堡肉排', D('249'), D('1.0'), False, 'TFDA R5500101 冷凍牛肉漢堡肉 249；密度：假設值'),
    'tuna': ('鮪魚（罐頭）', D('261'), D('0.9'), True, 'TFDA R6900101 香筍鮪魚罐頭 261；密度：假設值'),
    'pork_floss': ('肉鬆', D('513'), D('0.15'), True, 'TFDA R5600201 豬肉酥 513；密度：假設值（蓬鬆）'),
    'mayonnaise': ('沙拉醬（美乃滋）', D('630'), D('0.93'), True, 'TFDA P1100102 沙拉醬（2021 年）630；密度：USDA 4025 美乃滋 1 杯 220 g'),
    'peanut_butter': ('花生醬', D('657'), D('1.09'), True, 'TFDA P1300901 花生醬 657；密度：USDA 16398 花生醬 1 杯 258 g'),
    'jam': ('果醬', D('256'), D('1.3'), True, 'TFDA P1300301 草莓 272、P1300501 柚子 268、P1300601 桑葚 227 果醬平均；密度：假設值'),
    'chocolate_spread': ('巧克力醬', D('277'), D('1.3'), True, 'TFDA P1300201 巧克力醬（液體）277；密度：假設值'),
    'butter': ('奶油／乳瑪琳', D('711'), D('0.96'), True, 'TFDA M0900201 奶油（加鹽）699、M1000102 人造奶油 722 平均；密度：USDA 1001 奶油 1 杯 227 g'),
    'condensed_milk': ('煉乳', D('325'), D('1.29'), True, 'TFDA L0400201 加糖部份脫脂煉乳 325；密度：USDA 1095 煉乳 1 杯 306 g'),
    'milk_spread': ('奶酥醬', D('596'), D('1.0'), True, 'TFDA P1300101 法式奶酥醬 596；密度：假設值'),
    'youtiao': ('油條', D('551'), D('0.3'), True, 'TFDA R3000101 油條 551；密度：假設值（蓬鬆）'),
    'croquette': ('可樂餅（炸之前）', D('114'), D('0.8'), False, 'TFDA R3100101 冷凍可樂餅（奶汁）114；密度：假設值'),
    'onion_rings': ('洋蔥圈（炸之前）', D('281'), D('0.4'), False, 'TFDA R4400501 冷凍洋蔥圈 281；密度：假設值'),
    'sweet_bread': ('甜麵包（菠蘿、奶酥）', D('378'), D('0.3'), True, 'TFDA Q1000801 菠蘿麵包 378、Q1000401 奶酥麵包 377 平均；密度：假設值'),
    'cake': ('蛋糕', D('306'), D('0.45'), True, 'TFDA Q0900201 海綿蛋糕 344、Q0900101 乳酪蛋糕 296、Q0900701 黑森林蛋糕 277 平均；密度：假設值'),
    'cookies': ('餅乾', D('515'), D('0.5'), True, 'TFDA Q4100201 夾心餅乾 517、Q4100701 蘇打餅乾 512 平均；密度：假設值'),
    'potato_chips': ('洋芋片', D('553'), D('0.15'), True, 'TFDA Q4200201 洋芋片 553；密度：假設值（蓬鬆）'),
    'chocolate': ('巧克力', D('546'), D('1.2'), True, 'TFDA Q6100101 牛奶巧克力 546；密度：假設值'),
    'ice_cream': ('冰淇淋', D('182'), D('0.56'), True, 'TFDA Q2200201 香草冰淇淋 182；密度：USDA 19095 香草冰淇淋 1/2 杯 66 g'),
    'rice_ball': ('糯米飯糰（含油條、肉鬆）', D('335'), D('0.9'), True, 'TFDA R0300201 糯米飯糰 335；密度：假設值'),
    'onigiri': ('三角飯糰', D('219'), D('0.9'), True, 'TFDA R0300101 三角飯糰（肉鬆）219；密度：假設值'),
    'sticky_rice': ('油飯／米糕', D('246'), D('0.8'), True, 'TFDA R0500401 筒仔米糕 246；密度：假設值'),
    # Meat, seafood, eggs and blood products
    'chicken_breast': ('雞胸肉（熟）', D('156'), D('0.85'), False, 'TFDA I0402402 去皮清肉（肉雞，生）117 ÷ 約 0.75'),
    'duck': ('鴨肉（熟）', D('376'), D('0.85'), False, 'TFDA I0504101 鴨腿（生）282 ÷ 約 0.75'),
    'char_siu': ('叉燒', D('253'), D('0.9'), True, 'TFDA R5100101 叉燒肉 253；密度：假設值'),
    'beef_slices': ('牛肉火鍋片（雪花／五花肥牛）', D('333'), D('0.85'), False, 'TFDA I01101 牛肉火鍋片平均值（生）250 ÷ 約 0.75'),
    'beef_tendon': ('牛筋（滷）', D('119'), D('0.9'), True, 'TFDA R5101001 滷牛筋 119；密度：假設值'),
    'pork_liver': ('豬肝（熟）', D('183'), D('0.9'), False, 'TFDA I0320801 豬肝（生）137 ÷ 約 0.75；密度：假設值'),
    'mackerel': ('鯖魚（烤）', D('412'), D('0.85'), False, 'TFDA J0414803 鯖魚（烤 150 度 10 分）412'),
    'clam': ('蛤蠣（去殼）', D('46'), D('0.85'), False, 'TFDA J3101001 文蛤（去殼，生）37 ÷ 約 0.80'),
    'fish_ball': ('魚丸', D('160'), D('0.95'), False, 'TFDA R6100401 冷凍旗魚丸 160；密度：假設值'),
    'duck_blood': ('鴨血', D('29'), D('1.0'), False, 'TFDA I0520101 鴨血 29；密度：假設值'),
    'pig_blood_cake': ('豬血糕（米血）', D('194'), D('1.05'), False, 'TFDA R0600101 豬血糕 194；密度：假設值'),
    'century_egg': ('皮蛋', D('134'), D('1.0'), True, 'TFDA K01131 雞皮蛋平均值 134；密度：假設值'),
    'wonton': ('餛飩／抄手（煮熟）', D('145'), D('0.7'), False, 'TFDA R2201301 溫州餛飩（去湯）145；密度：假設值，比照水餃'),
    # Tofu, beans and nuts
    'fried_tofu_skin': ('油豆皮（炸豆皮）', D('388'), D('0.6'), True, 'TFDA R4700501 日式炸豆皮 388；密度：假設值'),
    'fried_tofu': ('油豆腐', D('160'), D('0.7'), True, 'TFDA R4701101 小三角油豆腐 160；密度：假設值'),
    'baiye_tofu': ('百頁豆腐', D('196'), D('1.0'), False, 'TFDA R4700801 百頁豆腐 196；密度：假設值'),
    'edamame': ('毛豆', D('129'), D('0.66'), False, 'TFDA H1100101 毛豆仁 129；密度：USDA 11212 毛豆 1 杯 155 g'),
    'peanuts': ('花生', D('558'), D('0.62'), False, 'TFDA C1705201 去膜花生仁（生）558；密度：USDA 16087 花生 1 杯 146 g'),
    'red_beans': ('紅豆（煮熟，未加糖）', D('128'), D('0.97'), False, 'TFDA H0405101 紅豆（乾）328 × 128/329（USDA 16002/16001 紅豆煮熟與乾的熱量比）；密度：USDA 16002 1 杯 230 g'),
    'mung_beans': ('綠豆（煮熟，未加糖）', D('104'), D('0.85'), False, 'TFDA H0705102 綠豆（乾）344 × 105/347（USDA 16081/16080）；密度：USDA 16081 1 杯 202 g'),
    'job_tears': ('薏仁（煮熟）', D('137'), D('0.66'), False, 'TFDA A1000102 薏仁（生）392 × 123/352（USDA 20006/20005 大麥仁煮熟與生的比例，假設薏仁相同）；密度：USDA 20006 1 杯 157 g'),
    # Vegetables
    'cucumber': ('小黃瓜', D('15'), D('0.5'), False, 'TFDA E6400201 花胡瓜 15；密度：假設值，比照切片蔬菜'),
    'daikon': ('白蘿蔔', D('18'), D('0.62'), False, 'TFDA E04001 白蘿蔔平均值 18；密度：USDA 11431 熟白蘿蔔 1 杯 147 g'),
    'bell_pepper': ('青椒／甜椒', D('29'), D('0.63'), False, 'TFDA E75001 甜椒平均值（青皮）29；密度：USDA 11333 青椒丁 1 杯 149 g'),
    'wood_ear': ('木耳', D('38'), D('0.45'), False, 'TFDA G0100101 木耳 38；密度：假設值'),
    'taro': ('芋頭', D('107'), D('0.56'), False, 'TFDA B0500302 檳榔心芋（2021 年）107；密度：USDA 11519 熟芋頭 1 杯 132 g'),
    'kimchi': ('泡菜（韓式）', D('35'), D('0.6'), True, 'TFDA R4400301 韓式泡菜 35；密度：假設值'),
    'green_beans': ('四季豆', D('30'), D('0.53'), False, 'TFDA H1000201 敏豆莢 30；密度：USDA 11053 熟四季豆 1 杯 125 g'),
    'bamboo_shoot': ('竹筍', D('25'), D('0.51'), False, 'TFDA E1500101 綠竹筍 25；密度：USDA 11027 熟竹筍 1 杯 120 g'),
    # Staples and noodles
    'pasta': ('義大利麵（熟）', D('158'), D('0.58'), False, 'USDA SR Legacy 20121 煮熟義大利麵 158（TFDA 只有乾通心麵）；密度：USDA 1 杯 124–151 g'),
    'udon': ('烏龍麵', D('129'), D('0.59'), False, 'TFDA R2001301 冷凍烏龍麵 129；密度：比照麵條'),
    'glass_noodles': ('冬粉（煮熟）', D('100'), D('0.6'), False, 'TFDA R4600201 冬粉（乾）351 ÷ 3.5（營養師：乾冬粉吸水可達原重 2–3 倍，取 2.5 倍，假設值）；密度：假設值'),
    'flat_rice_noodles': ('粄條／河粉', D('129'), D('0.6'), False, 'TFDA R1100501 米粄條 129；密度：比照米粉'),
    'rice_cake': ('年糕', D('220'), D('1.1'), False, 'TFDA Q0100101 冷藏寧波年糕 220；密度：假設值'),
    'sweet_bun': ('甜包子（豆沙、芋泥、奶黃）', D('255'), D('0.45'), False, 'TFDA R2300401 冷凍豆沙包 247、R2300301 冷凍芋泥包 263 平均；密度：比照肉包'),
    'congee': ('粥（廣東粥）', D('81'), D('1.0'), True, 'TFDA R0100101 廣東粥 81（含肉、蛋）；密度：假設值'),
    # Sauces
    'coconut_milk': ('椰漿（泰式咖哩湯汁）', D('208'), D('0.96'), False, 'TFDA P0201101 椰漿 208；密度：USDA 12118 椰奶 1 杯 226 g'),
    'tomato_sauce': ('番茄醬汁（紅醬）', D('70'), D('1.12'), True, 'TFDA P1001301 蕃茄義大利麵醬 70；密度：USDA 6931 1/2 杯 132 g'),
    'cream_sauce': ('白醬', D('61'), D('1.05'), True, 'TFDA P1001101 白醬 61；密度：假設值'),
    'pesto': ('青醬', D('83'), D('1.05'), True, 'TFDA P1001201 青醬 83；密度：假設值'),
    'black_pepper_sauce': ('黑胡椒醬', D('117'), D('1.1'), True, 'TFDA P1002801 黑胡椒醬 117；密度：假設值'),
    'mushroom_sauce': ('蘑菇醬', D('58'), D('1.05'), True, 'TFDA P1003701 蘑菇醬 58；密度：假設值'),
    'sesame_paste': ('芝麻醬（麻醬、胡麻醬）', D('601'), D('1.01'), True, 'TFDA C1610102 白芝麻（熟，2022 年）601，芝麻醬幾乎全是芝麻；密度：USDA 12166 芝麻醬 1 大匙 15 g'),
    # Drinks
    'rice_milk': ('米漿', D('62'), D('1.04'), True, 'TFDA R1300101 米漿（散裝）62；密度：假設值'),
    'winter_melon_tea': ('冬瓜茶', D('33'), D('1.03'), True, 'TFDA O0702801 冬瓜茶 33；密度：假設值'),
    'sugarcane_juice': ('甘蔗汁', D('76'), D('1.07'), False, 'TFDA D3930101 紅甘蔗汁 76；密度：假設值'),
    'apple_juice': ('蘋果汁（100%）', D('51'), D('1.05'), False, 'TFDA O0101301 蘋果汁（100%）51；密度：USDA 9016 1 杯 248 g'),
    'yakult': ('養樂多（多多）', D('68'), D('1.05'), True, 'TFDA L0308101 脫脂稀釋發酵乳 68；密度：假設值'),
    'cocoa_milk': ('可可（鮮奶可可）', D('80'), D('1.05'), True, 'TFDA L1000101 鮮奶可可 80（含糖）；密度：假設值'),
    'oat_milk': ('燕麥奶／燕麥漿', D('44'), D('1.03'), True, 'TFDA R1500101 燕麥奶 44；密度：假設值'),
    'sports_drink': ('運動飲料', D('28'), D('1.02'), True, 'TFDA O0703301 運動飲料 28；密度：假設值'),
    'diet_soda': ('無糖汽水（零卡可樂）', D('1'), D('1.0'), True, 'TFDA O0600201 可樂（低熱量）1；密度：假設值'),
    'water': ('水（氣泡水）', D('0'), D('1.0'), False, '水沒有熱量'),
    # Desserts and toppings (sugar syrup comes from the method sweet_soup)
    'jelly_topping': ('仙草凍／愛玉／寒天', D('19'), D('1.0'), False, 'TFDA Q2100102 仙草凍（2020 年）19，愛玉、寒天熱量更低；密度：假設值'),
    'pudding': ('布丁', D('110'), D('1.05'), True, 'TFDA Q2102301 黃布丁 110；密度：假設值'),
    'douhua': ('豆花（未加糖水）', D('39'), D('1.0'), False, 'TFDA Q2104201 傳統豆花（未加糖）39；密度：假設值'),
    'taro_balls': ('芋圓／地瓜圓／小湯圓', D('214'), D('1.1'), False, 'TFDA R4100101 芋圓（未烹調）214，煮熟吸水後會略低；密度：假設值'),
    'cream': ('鮮奶油（奶蓋）', D('340'), D('0.6'), False, 'TFDA M0900301 奶油（液態）340；密度：假設值（打發）'),
    # ---- meats (2026-11-26, docs/nutrition_model_v0.md section 9) ----
    'chicken_thigh': ('雞腿肉（去骨，熟）', D('220'), D('0.85'), False, 'TFDA I0404501 去皮去骨雞腿（肉雞，生）165 ÷ 約 0.75'),
    'chicken_wing': ('雞翅（熟，可吃部分）', D('280'), D('0.85'), False, 'TFDA I04062 三節翅平均值（生，去骨含皮）210 ÷ 約 0.75；整隻帶骨廢棄率 42.4%'),
    'chicken_skin': ('雞皮（熟）', D('589'), D('0.9'), False, 'TFDA I0421001 雞皮（肉雞，生）442 ÷ 約 0.75（煎烤會逼出部分油，可能偏高）'),
    'chicken_gizzard': ('雞胗（熟）', D('119'), D('0.95'), False, 'TFDA I0420401 雞胗（肉雞，生）89 ÷ 約 0.75；密度：假設值'),
    'chicken_heart': ('雞心（熟）', D('253'), D('0.95'), False, 'TFDA I0420101 雞心（肉雞，生）190 ÷ 約 0.75；密度：假設值'),
    'chicken_liver': ('雞肝（熟）', D('148'), D('0.95'), False, 'TFDA I0420301 雞肝（肉雞，生）111 ÷ 約 0.75；密度：假設值'),
    'chicken_feet': ('雞腳（滷，可吃部分）', D('209'), D('0.9'), False, 'TFDA I0420801 雞腳（肉雞，生，去骨）209；燉滷後與生的相近（USDA SR Legacy 5335 煮熟雞腳 215），不除產率；整隻帶骨廢棄率 58.2%'),
    'turkey': ('火雞肉（熟）', D('188'), D('0.85'), False, 'TFDA I0700101 火雞肉（生，含皮去骨）141 ÷ 約 0.75'),
    'pork_shoulder': ('梅花肉／豬肩胛（熟）', D('393'), D('0.85'), False, 'TFDA I0300401 豬肩胛肉（生）295 ÷ 約 0.75'),
    'pork_jowl': ('松阪豬／豬頸肉（熟）', D('379'), D('0.85'), False, 'TFDA I0310301 豬頸肉（生）284 ÷ 約 0.75'),
    'pork_lean': ('豬瘦肉（後腿，熟）', D('160'), D('0.85'), False, 'TFDA I0302301 豬後腿瘦肉（生）120 ÷ 約 0.75'),
    'pork_tenderloin': ('豬小里肌（熟）', D('185'), D('0.85'), False, 'TFDA I0306101 豬小里肌（生）139 ÷ 約 0.75'),
    'pork_ribs': ('豬小排／肋排（熟，可吃部分）', D('383'), D('0.85'), False, 'TFDA I0304301 豬小排（生，去骨）287 ÷ 約 0.75；整塊帶骨廢棄率 40.9%'),
    'pork_knuckle': ('豬腳（滷，可吃部分）', D('237'), D('0.95'), True, 'TFDA R5101101 滷豬腳（去骨）237；帶骨廢棄率 37%；密度：假設值'),
    'pork_intestine': ('豬大腸（熟）', D('264'), D('0.95'), False, 'TFDA I0321801 豬大腸（生）198 ÷ 約 0.75；密度：假設值'),
    'pork_stomach': ('豬肚（熟）', D('137'), D('0.95'), False, 'TFDA I0321201 熟豬肚（水煮）137；密度：假設值'),
    'pig_blood': ('豬血（豬血湯的豬血）', D('29'), D('1.0'), False, 'TFDA I0320601 豬血 29；密度：假設值'),
    'pork_kidney': ('豬腰（熟）', D('109'), D('0.95'), False, 'TFDA I0321601 豬腎（生）82 ÷ 約 0.75；密度：假設值'),
    'pork_heart': ('豬心（熟）', D('171'), D('0.95'), False, 'TFDA I0320101 豬心（生）128 ÷ 約 0.75；密度：假設值'),
    'pork_ear': ('豬耳朵（滷）', D('292'), D('0.95'), False, 'TFDA I0320401 豬耳（生）219 ÷ 約 0.75；密度：假設值'),
    'pork_tongue': ('豬舌（熟）', D('247'), D('0.95'), False, 'TFDA I0320501 豬舌（生）185 ÷ 約 0.75；密度：假設值'),
    'beef_brisket': ('牛腩（熟）', D('322'), D('0.85'), False, 'TFDA I0104101 牛前胸肉 331、I0104201 牛修清前胸肉 120（生）平均 ÷ 約 0.70（比照牛肉）；牛腩肥瘦不一，取平均'),
    'beef_steak': ('牛排（熟）', D('260'), D('0.85'), False, 'TFDA I0100301 沙朗 162、I0106201 腓力 184、I0106101 紐約克 200（生）平均 ÷ 約 0.70'),
    'beef_short_rib': ('牛小排（熟）', D('414'), D('0.85'), False, 'TFDA I0100101 去骨牛小排（生）290 ÷ 約 0.70'),
    'beef_tripe': ('牛肚（熟）', D('75'), D('0.95'), False, 'TFDA I01201 牛肚平均值（生）56 ÷ 約 0.75；密度：假設值'),
    'lamb': ('羊肉（熟）', D('245'), D('0.85'), False, 'TFDA I0210101 綿羊肉切片 198、I0200301 山羊後腿肉火鍋片 170（生）平均 ÷ 約 0.75'),
    'goose': ('鵝肉（熟）', D('249'), D('0.85'), False, 'TFDA I0600101 鵝肉（生，含皮去骨）187 ÷ 約 0.75'),
    'duck_wing': ('鴨翅（滷，可吃部分）', D('227'), D('0.85'), False, 'TFDA I0520601 鴨翅（生，去骨）170 ÷ 約 0.75；整隻帶骨廢棄率 57.2%'),
    'duck_gizzard': ('鴨胗（滷）', D('129'), D('0.95'), False, 'TFDA I0520201 鴨胗（生）97 ÷ 約 0.75；密度：假設值'),
    'duck_intestine': ('鴨腸（熟）', D('125'), D('0.95'), False, 'TFDA I0520401 鴨腸（生）94 ÷ 約 0.75；密度：假設值'),
    'jerky': ('肉乾（豬、牛）', D('336'), D('0.9'), True, 'TFDA R5200101 牛肉乾 335、R5200201 片狀豬肉乾 329、R5200301 條狀豬肉乾 345 平均；密度：假設值'),
    'chinese_bacon': ('臘肉', D('525'), D('1.0'), True, 'TFDA R5100901 臘肉（五花肉）525；密度：假設值'),
    'luncheon_meat': ('午餐肉（罐頭）', D('315'), D('1.0'), True, 'TFDA 沒有，用 USDA SR Legacy 7908 豬肉火腿午餐肉罐頭 315；密度：假設值'),
    # ---- seafood (2026-11-26, docs/nutrition_model_v0.md section 10) ----
    'tilapia': ('台灣鯛魚片（熟）', D('130'), D('0.85'), False, 'TFDA J0412101 台灣鯛魚片（水煮）130'),
    'cod': ('鱈魚（圓鱈／扁鱈，熟）', D('302'), D('0.85'), False, 'TFDA J0416301 犬牙南極魚切片（圓鱈，生）282、J0415701 鰈魚切片（扁鱈，生）201 平均 ÷ 約 0.80'),
    'saury': ('秋刀魚（烤，可吃部分）', D('346'), D('0.85'), False, 'TFDA J0416501 秋刀魚（生，去皮）277 ÷ 約 0.80'),
    'hairtail': ('白帶魚（熟，可吃部分）', D('128'), D('0.85'), False, 'TFDA J0413801 白帶魚（生，含皮）102 ÷ 約 0.80'),
    'swordfish': ('旗魚（熟）', D('139'), D('0.85'), False, 'TFDA J0414901 旗魚切片（生）111 ÷ 約 0.80'),
    'sea_bass': ('鱸魚（熟，可吃部分）', D('139'), D('0.85'), False, 'TFDA J0404501 日本花鱸（生，含皮）111 ÷ 約 0.80'),
    'pomfret': ('鯧魚（熟，可吃部分）', D('155'), D('0.85'), False, 'TFDA J0415401 銀鯧（生，含皮）124 ÷ 約 0.80'),
    'milkfish_belly': ('虱目魚肚（熟）', D('428'), D('0.85'), False, 'TFDA J0401201 虱目魚腹肉（生）342 ÷ 約 0.80'),
    'spanish_mackerel': ('土魠魚（熟）', D('220'), D('0.85'), False, 'TFDA J0414401 康氏馬加鰆切片（生，含皮）176 ÷ 約 0.80'),
    'salmon_sashimi': ('鮭魚生魚片', D('222'), D('0.85'), False, 'TFDA J0402404 大西洋鮭魚生魚片 222'),
    'tuna_sashimi': ('鮪魚生魚片', D('100'), D('0.85'), False, 'TFDA J0414601 鮪魚生魚片 100'),
    'eel': ('蒲燒鰻', D('272'), D('0.9'), True, 'TFDA R7500201 日本鰻鱺魚片（蒲燒）272；密度：假設值'),
    'whitebait': ('魩仔魚（熟）', D('124'), D('0.6'), False, 'TFDA J04006 魩仔魚平均值（加工，水煮）124；密度：假設值'),
    'dried_small_fish': ('小魚乾', D('335'), D('0.45'), False, 'TFDA J0800101 小魚干（乾貨）335；密度：假設值'),
    'shishamo': ('柳葉魚（熟，整尾）', D('181'), D('0.85'), False, 'TFDA J0416601 毛鱗魚（生，含卵，整尾）145 ÷ 約 0.80；密度：假設值'),
    'oyster': ('蚵仔（熟，去殼）', D('61'), D('0.68'), False, 'TFDA J3100201 真牡蠣（去殼，生）49 ÷ 約 0.80；密度：USDA SR Legacy 15170 罐頭牡蠣瀝乾 1 杯 162 g'),
    'oyster_omelette': ('蚵仔煎（不含醬）', D('192'), D('0.9'), True, 'TFDA R3000301 蚵仔煎（不含醬料）192；密度：假設值'),
    'crab': ('蟹肉（熟）', D('153'), D('0.57'), False, 'TFDA J2500101 紅蟳（生，可食部位）122 ÷ 約 0.80；密度：USDA SR Legacy 15140 煮熟藍蟹 1 杯 135 g'),
    'crab_stick': ('蟹肉棒（魚漿）', D('118'), D('1.0'), False, 'TFDA R6700101 冷凍蟹味棒 118；密度：假設值'),
    'scallop': ('干貝（熟）', D('71'), D('0.85'), False, 'TFDA J3200101 干貝（冷凍，生）57 ÷ 約 0.80；密度：假設值'),
    'mussel': ('淡菜（熟，去殼）', D('120'), D('0.63'), False, 'TFDA J3100501 綠殼菜蛤（去殼，生）96 ÷ 約 0.80；密度：USDA SR Legacy 15164 淡菜（生）1 杯 150 g'),
    'octopus': ('章魚（熟）', D('76'), D('0.85'), False, 'TFDA J3500201 章魚（生）61 ÷ 約 0.80；密度：假設值'),
    'small_squid': ('小卷／透抽（熟）', D('90'), D('0.85'), False, 'TFDA J3500501 台灣鎖管（生）72 ÷ 約 0.80'),
    'squid_ball': ('花枝丸', D('166'), D('0.95'), False, 'TFDA R6100101 冷凍花枝丸 166；密度：假設值'),
    'shrimp_ball': ('蝦丸', D('123'), D('0.95'), False, 'TFDA R6100601 冷凍蝦丸 123；密度：假設值'),
    'kamaboko': ('魚板', D('128'), D('1.0'), False, 'TFDA R6700301 魚板 128；密度：假設值'),
    'dried_shrimp': ('蝦米', D('264'), D('0.55'), False, 'TFDA J2300201 蝦米（乾貨）264；密度：假設值'),
    # ---- vegetables (2026-12-23, docs/nutrition_model_v0.md section 11) ----
    'cauliflower': ('白花椰菜', D('23'), D('0.52'), False, 'TFDA E5800101 花椰菜 23；密度：USDA 11136 熟花椰菜 1/2 杯 62 g'),
    'baby_broccoli': ('青花筍', D('32'), D('0.66'), False, 'TFDA E5800601 青花菜筍 32；密度：比照青花菜（假設值）'),
    'asparagus': ('蘆筍', D('22'), D('0.76'), False, 'TFDA E17002 綠蘆筍平均值 22；密度：USDA 11012 熟蘆筍 1/2 杯 90 g'),
    'water_bamboo': ('茭白筍', D('20'), D('0.51'), False, 'TFDA E1300101 茭白筍 20；密度：比照竹筍（假設值）'),
    'baby_corn': ('玉米筍', D('33'), D('0.63'), False, 'TFDA E1300201 玉米筍 33；密度：比照玉米（假設值）'),
    'celery': ('芹菜', D('15'), D('0.63'), False, 'TFDA E37002 芹菜平均值 15；密度：USDA 11144 熟芹菜丁 1 杯 150 g'),
    'burdock': ('牛蒡', D('84'), D('0.53'), False, 'TFDA E0100101 牛蒡 84；密度：USDA 11105 熟牛蒡 1 杯 125 g'),
    'lotus_root': ('蓮藕', D('65'), D('0.51'), False, 'TFDA B0900101 蓮藕 65；密度：USDA 11255 熟蓮藕 1/2 杯 60 g'),
    'chinese_yam': ('山藥', D('85'), D('0.61'), False, 'TFDA B01002 山藥平均值 85；密度：USDA 11259 熟山藥塊 1 杯 145 g'),
    'kohlrabi': ('大頭菜', D('20'), D('0.70'), False, 'TFDA E0900101 球莖甘藍 20；密度：USDA 11242 熟大頭菜片 1 杯 165 g'),
    'water_chestnut': ('荸薺', D('48'), D('0.52'), False, 'TFDA B0800102 荸薺(2025年取樣) 48；密度：USDA 11588 荸薺片 1/2 杯 62 g'),
    'beetroot': ('甜菜根', D('37'), D('0.72'), False, 'TFDA E0300102 根菾菜根(2023年取樣) 37；密度：USDA 11081 熟甜菜根片 1/2 杯 85 g'),
    'cabbage': ('高麗菜', D('23'), D('0.63'), False, 'TFDA E30001 甘藍平均值 23；密度：USDA 11110 熟高麗菜絲 1/2 杯 75 g'),
    'red_cabbage': ('紫高麗菜', D('28'), D('0.30'), False, 'TFDA E3000201 紫色甘藍 28；密度：USDA 11112 紫高麗菜絲（生）1 杯 70 g'),
    'napa_cabbage': ('大白菜', D('17'), D('0.65'), False, 'TFDA E33001 結球白菜平均值 17；密度：比照葉菜類（假設值）'),
    'small_pak_choi': ('小白菜', D('14'), D('0.72'), False, 'TFDA E3200602 小白菜(土植)(3月取樣) 14；密度：USDA 11117 熟白菜（pak-choi）1 杯 170 g'),
    'bok_choy': ('青江菜', D('13'), D('0.72'), False, 'TFDA E3201202 青江菜(土植)(3月取樣) 13；密度：USDA 11117 熟白菜（pak-choi）1 杯 170 g'),
    'water_spinach': ('空心菜', D('20'), D('0.65'), False, 'TFDA E5600102 蕹菜(土植)(4月取樣) 20；密度：比照葉菜類（假設值）'),
    'spinach': ('菠菜', D('18'), D('0.76'), False, 'TFDA E5000101 菠菜 18；密度：USDA 11458 熟菠菜 1 杯 180 g'),
    'sweet_potato_leaves': ('地瓜葉', D('28'), D('0.83'), False, 'TFDA E3100101 甘藷葉 28；密度：國健署《每日飲食指南》：生 100 g 煮熟約半碗，1 碗當 240 mL'),
    'yu_choy': ('油菜', D('13'), D('0.65'), False, 'TFDA E3201101 油菜(有機) 13；密度：比照葉菜類（假設值）'),
    'leaf_lettuce': ('大陸妹／A 菜', D('16'), D('0.65'), False, 'TFDA E53001 不結球萵苣平均值 16；密度：比照葉菜類（假設值）'),
    'iceberg_lettuce': ('生菜（結球萵苣）', D('13'), D('0.30'), False, 'TFDA E5300601 結球萵苣 13；密度：USDA 11252 結球萵苣絲 1 杯 72 g'),
    'gai_lan': ('芥藍', D('20'), D('0.63'), False, 'TFDA E3900101 芥藍菜 20；密度：國健署《每日飲食指南》：生 100 g 煮熟約 2/3 碗，1 碗當 240 mL'),
    'amaranth': ('莧菜', D('20'), D('0.83'), False, 'TFDA E4800101 白莧菜 17、E4800201 紅莧菜 22 平均；密度：國健署《每日飲食指南》：生 100 g 煮熟約半碗，1 碗當 240 mL'),
    'garland_chrysanthemum': ('茼蒿', D('16'), D('0.65'), False, 'TFDA E4600101 茼蒿 16；密度：比照葉菜類（假設值）'),
    'mustard_greens': ('芥菜', D('19'), D('0.65'), False, 'TFDA E38004 芥菜平均值 19；密度：比照葉菜類（假設值）'),
    'chayote_shoots': ('龍鬚菜', D('24'), D('0.65'), False, 'TFDA E4700101 隼人瓜苗 24；密度：比照葉菜類（假設值）'),
    'water_snowflake': ('水蓮', D('17'), D('0.65'), False, 'TFDA E9500101 龍骨瓣莕菜 17；密度：比照葉菜類（假設值）'),
    'garlic_chives': ('韭菜', D('23'), D('0.65'), False, 'TFDA E2600201 韮菜 23；密度：比照葉菜類（假設值）'),
    'gynura': ('紅鳳菜', D('22'), D('0.65'), False, 'TFDA E3400201 紅鳳菜 22；密度：比照葉菜類（假設值）'),
    'pea_shoots': ('豆苗', D('31'), D('0.65'), False, 'TFDA E5400101 豌豆苗 31；密度：比照葉菜類（假設值）'),
    'luffa': ('絲瓜', D('19'), D('0.75'), False, 'TFDA E6800101 絲瓜 19；密度：USDA 11221 熟絲瓜 1 杯 178 g'),
    'winter_melon': ('冬瓜', D('11'), D('0.74'), False, 'TFDA E62001 冬瓜平均值 11；密度：USDA 11594 熟冬瓜塊 1 杯 175 g'),
    'bitter_melon': ('苦瓜', D('19'), D('0.52'), False, 'TFDA E6500101 苦瓜(白皮) 19；密度：USDA 11025 熟苦瓜 1 杯 124 g'),
    'zucchini': ('櫛瓜', D('14'), D('0.76'), False, 'TFDA E7100101 黃櫛瓜 15、E7100201 綠櫛瓜 13 平均；密度：USDA 11478 熟櫛瓜片 1 杯 180 g'),
    'large_cucumber': ('大黃瓜', D('14'), D('0.56'), False, 'TFDA E6400101 胡瓜 14；密度：USDA 11206 去皮黃瓜塊 1 杯 133 g'),
    'chayote': ('佛手瓜', D('22'), D('0.68'), False, 'TFDA E6600102 隼人瓜(2023年取樣) 22；密度：USDA 11150 熟佛手瓜 1 杯 160 g'),
    'bottle_gourd': ('瓠瓜（蒲瓜）', D('18'), D('0.62'), False, 'TFDA E70001 蒲瓜平均值 18；密度：USDA 11219 熟瓠瓜塊 1 杯 146 g'),
    'snow_peas': ('荷蘭豆', D('41'), D('0.68'), False, 'TFDA H1200201 豌豆莢 41；密度：USDA 11301 熟豌豆莢 1 杯 160 g'),
    'sugar_snap_peas': ('甜豆', D('42'), D('0.68'), False, 'TFDA H1200401 甜豌豆莢 42；密度：USDA 11301 熟豌豆莢 1 杯 160 g'),
    'green_peas': ('豌豆仁', D('96'), D('0.68'), False, 'TFDA H1200501 冷凍豌豆仁 96；密度：USDA 11305 熟豌豆仁 1 杯 160 g'),
    'long_beans': ('長豆', D('35'), D('0.44'), False, 'TFDA H0800101 豇豆(莢) 35；密度：USDA 11200 熟長豆 1 杯 104 g'),
    'lima_beans': ('皇帝豆', D('112'), D('0.72'), False, 'TFDA H0900101 萊豆仁(帶膜) 112；密度：USDA 11032 熟皇帝豆 1 杯 170 g'),
    'soybean_sprouts': ('黃豆芽', D('47'), D('0.40'), False, 'TFDA E7700401 黃豆芽 47；密度：USDA 11453 熟黃豆芽 1 杯 94 g'),
    'okra': ('秋葵', D('36'), D('0.68'), False, 'TFDA E7600101 黃秋葵 36；密度：USDA 11279 熟秋葵片 1/2 杯 80 g'),
    'shiitake': ('香菇', D('39'), D('0.61'), False, 'TFDA G08001 香菇平均值 39；密度：USDA 11269 熟香菇 1 杯 145 g'),
    'enoki': ('金針菇', D('37'), D('0.61'), False, 'TFDA G1600101 金針菇 37；密度：比照香菇（假設值）'),
    'king_oyster_mushroom': ('杏鮑菇', D('41'), D('0.51'), False, 'TFDA G13002 杏鮑菇平均值 41；密度：比照 USDA 11243 烤波特菇片 1 杯 121 g'),
    'shimeji': ('鴻喜菇', D('30'), D('0.46'), False, 'TFDA G1900101 鴻喜菇 30；密度：比照 USDA 11263 炒洋菇 1 杯 108 g'),
    'oyster_mushroom': ('秀珍菇', D('28'), D('0.46'), False, 'TFDA G1200101 秀珍菇 28；密度：比照 USDA 11263 炒洋菇 1 杯 108 g'),
    'button_mushroom': ('洋菇', D('25'), D('0.46'), False, 'TFDA G2000101 洋菇 25；密度：USDA 11263 炒洋菇 1 杯 108 g'),
    'white_fungus': ('白木耳', D('31'), D('0.45'), False, 'TFDA G0200101 銀耳 31；密度：比照木耳（假設值）'),
    'wakame': ('海帶芽／紫菜（泡開的）', D('45'), D('0.34'), False, 'TFDA 只有鹽醃和乾的，用 USDA SR Legacy 11669 新鮮裙帶菜 45（11446 新鮮紫菜 35 相近）；密度：USDA 11669 1/8 杯 10 g'),
    'nori': ('海苔（乾的，飯糰、壽司用）', D('268'), D('0.02'), False, 'TFDA F0210101 紫菜 268；密度：假設值，一張 2.6 g（USDA 11446）又薄又鬆'),
    # ---- TFND 2025 UPDATE1 expansion (2026-12-25, docs/nutrition_model_v0.md section 12) ----
    'mountain_fern': ('山蘇', D('26'), D('0.65'), False, 'TFDA E8700101 山蘇菜 26；密度：比照葉菜類（假設值）'),
    'vegetable_fern': ('過貓', D('27'), D('0.65'), False, 'TFDA E9300101 過溝菜蕨 27；密度：比照葉菜類（假設值）'),
    'malabar_spinach': ('皇宮菜', D('22'), D('0.65'), False, 'TFDA E9900101 皇宮菜 22；密度：比照葉菜類（假設值）'),
    'madeira_vine': ('川七（藤三七）', D('21'), D('0.65'), False, 'TFDA E5200201 藤三七 21；密度：比照葉菜類（假設值）'),
    'scallion': ('青蔥', D('31'), D('0.42'), False, 'TFDA E23001 青蔥平均值 31；密度：USDA 11291 青蔥 1 杯 100 g'),
    'alfalfa_sprouts': ('苜蓿芽', D('20'), D('0.14'), False, 'TFDA E7700201 苜蓿芽 20；密度：USDA 11001 苜蓿芽 1 杯 33 g'),
    'red_bell_pepper': ('紅甜椒', D('34'), D('0.63'), False, 'TFDA E7500202 甜椒(紅皮)(20205年取樣) 34；密度：比照青椒（USDA 11333）'),
    'yellow_bell_pepper': ('黃甜椒', D('28'), D('0.63'), False, 'TFDA E7500301 甜椒(黃皮) 28；密度：比照青椒（USDA 11333）'),
    'thai_basil': ('九層塔', D('27'), D('0.20'), False, 'TFDA E2700101 九層塔 27；密度：蓬鬆葉片（假設值）'),
    'cilantro': ('香菜（芫荽）', D('26'), D('0.20'), False, 'TFDA E4000101 芫荽 26；密度：蓬鬆葉片（假設值）'),
    'garlic': ('大蒜', D('122'), D('0.58'), False, 'TFDA E2100101 大蒜 122；密度：USDA 11215 大蒜 1 杯 136 g'),
    'jicama': ('豆薯', D('31'), D('0.55'), False, 'TFDA B0600101 豆薯 31；密度：USDA 11603 豆薯片 1 杯 130 g'),
    'water_caltrop': ('菱角', D('118'), D('0.70'), False, 'TFDA B1000201 菱角仁(生) 118；密度：假設值'),
    'straw_mushroom': ('草菇', D('31'), D('0.61'), False, 'TFDA G0300102 草菇(2025年取樣) 31；密度：比照香菇（假設值）'),
    'maitake': ('舞菇', D('28'), D('0.46'), False, 'TFDA G1800101 舞菇 28；密度：比照鴻喜菇（假設值）'),
    'abalone_mushroom': ('鮑魚菇', D('22'), D('0.46'), False, 'TFDA G1500201 鮑魚菇 22；密度：比照秀珍菇（假設值）'),
    'golden_oyster_mushroom': ('珊瑚菇', D('33'), D('0.46'), False, 'TFDA G1400301 珊瑚菇 33；密度：比照秀珍菇（假設值）'),
    'lions_mane_mushroom': ('猴頭菇', D('30'), D('0.51'), False, 'TFDA G2300101 猴頭菇 30；密度：比照杏鮑菇（假設值）'),
    'wax_apple': ('蓮霧', D('39'), D('0.65'), False, 'TFDA D18001 蓮霧平均值(粉紅色種) 39；密度：假設值，比照切塊水果'),
    'sugar_apple': ('釋迦', D('104'), D('0.70'), False, 'TFDA D1200101 釋迦 104；密度：假設值，比照切塊水果'),
    'passion_fruit': ('百香果', D('102'), D('1.00'), False, 'TFDA D0400101 百香果(台農一號) 102；密度：USDA 9231 百香果肉 1 杯 236 g'),
    'melon': ('洋香瓜／哈密瓜', D('30'), D('0.68'), False, 'TFDA D20001 甜瓜平均值(光皮洋香瓜) 30；密度：USDA 9181 切塊 1 杯 160 g'),
    'pear': ('水梨（豐水梨）', D('36'), D('0.59'), False, 'TFDA D3000206 豐水梨 36；密度：USDA 9252 切片 1 杯 140 g'),
    'peach': ('水蜜桃', D('39'), D('0.65'), False, 'TFDA D28001 水蜜桃平均值 39；密度：USDA 9236 切片 1 杯 154 g'),
    'lychee': ('荔枝', D('65'), D('0.80'), False, 'TFDA D22001 荔枝平均值 65；密度：USDA 9164 荔枝果肉 1 杯 190 g'),
    'longan': ('龍眼', D('72'), D('0.80'), False, 'TFDA D2300101 龍眼 72；密度：比照荔枝（假設值）'),
    'pomelo': ('文旦柚', D('48'), D('0.80'), False, 'TFDA D3500102 文旦(2023年取樣) 48；密度：USDA 9273 柚子瓣 1 杯 190 g'),
    'grapefruit': ('葡萄柚', D('37'), D('0.76'), False, 'TFDA D3700201 紅寶石葡萄柚(古坑) 37；密度：USDA 9112 瓣 1 杯 180 g'),
    'avocado': ('酪梨', D('65'), D('0.63'), False, 'TFDA D0900101 酪梨(綠皮) 65；密度：USDA 9037 切塊 1 杯 150 g'),
    'blueberry': ('藍莓', D('53'), D('0.63'), False, 'TFDA D5000101 藍莓(台灣) 53；密度：USDA 9050 藍莓 1 杯 148 g'),
    'starfruit': ('楊桃', D('32'), D('0.56'), False, 'TFDA D16001 楊桃平均值 32；密度：USDA 9060 切片 1 杯 132 g'),
    'jujube': ('蜜棗', D('43'), D('0.65'), False, 'TFDA D31001 蜜棗平均值(大) 43；密度：假設值，比照切塊水果'),
    'persimmon': ('甜柿', D('57'), D('0.70'), False, 'TFDA D27002 甜柿平均值 57；密度：假設值，比照切塊水果'),
    'mulberry': ('桑葚', D('32'), D('0.59'), False, 'TFDA D1300101 桑葚 32；密度：USDA 9190 桑葚 1 杯 140 g'),
    'almonds': ('杏仁果', D('588'), D('0.60'), True, 'TFDA C0110201 甘扁桃仁(熟) 588；密度：USDA 12061 杏仁果 1 杯 143 g'),
    'walnuts': ('核桃', D('667'), D('0.50'), False, 'TFDA C0405101 生核桃 667；密度：USDA 12155 核桃仁 1 杯 117 g'),
    'cashews': ('腰果', D('568'), D('0.58'), False, 'TFDA C0805101 腰果(生) 568；密度：USDA 12087 腰果 1 杯 137 g'),
    'pistachios': ('開心果', D('601'), D('0.52'), True, 'TFDA C0710101 開心果 601；密度：USDA 12151 開心果仁 1 杯 123 g'),
    'macadamia': ('夏威夷豆', D('700'), D('0.57'), True, 'TFDA C0310101 原味夏威夷豆 700；密度：USDA 12131 夏威夷豆 1 杯 134 g'),
    'chia_seeds': ('奇亞籽', D('483'), D('0.70'), False, 'TFDA C1505101 奇亞子 483；密度：假設值（乾種子）'),
    'flax_seeds': ('亞麻仁籽', D('524'), D('0.71'), False, 'TFDA C1305101 亞麻仁籽 524；密度：USDA 12220 亞麻仁籽 1 杯 168 g'),
    'black_sesame': ('黑芝麻（熟）', D('591'), D('0.61'), True, 'TFDA C1610202 黑芝麻(熟)(2022年取樣) 591；密度：USDA 12023 芝麻 1 杯 144 g'),
    'low_fat_milk': ('低脂鮮乳', D('43'), D('1.03'), False, 'TFDA L0106101 低脂鮮乳 43；密度：比照全脂鮮乳'),
    'black_soy_milk': ('黑豆漿（無糖）', D('33'), D('1.03'), False, 'TFDA H0650101 黑豆漿(青仁)(無糖)(2025年取樣) 33；密度：比照無糖豆漿'),
    'potsticker': ('豬肉鍋貼', D('238'), D('0.75'), True, 'TFDA R2201401 豬肉鍋貼 238；密度：假設值，比照水餃'),
    'xiaolongbao': ('小籠包', D('242'), D('0.65'), True, 'TFDA R2301101 小籠包 242；密度：假設值'),
    'shaobing': ('燒餅', D('323'), D('0.35'), True, 'TFDA R2700401 燒餅 323；密度：假設值（酥皮）'),
    'chive_box': ('韭菜盒子', D('217'), D('0.65'), True, 'TFDA R2800101 韭菜盒子 217；密度：假設值'),
    'shumai': ('燒賣', D('188'), D('0.85'), False, 'TFDA R2900101 冷凍燒賣 188；密度：假設值'),
    'zongzi': ('肉粽', D('235'), D('0.90'), True, 'TFDA R0400101 肉粽 235；密度：假設值'),
    'pickled_mustard': ('酸菜', D('19'), D('0.75'), True, 'TFDA R4401401 酸菜 19；密度：假設值'),
    'zha_cai': ('榨菜', D('27'), D('0.75'), True, 'TFDA R4401301 榨菜 27；密度：假設值'),
    'peanut_gluten': ('花生麵筋', D('206'), D('0.90'), True, 'TFDA R4900101 花生麵筋罐頭 206；密度：假設值'),
    'seitan_roll': ('麵腸（未調味）', D('138'), D('0.95'), False, 'TFDA R1700201 麵腸(未調味) 138；密度：假設值'),
    'sesame_tangyuan': ('芝麻湯圓', D('352'), D('1.05'), False, 'TFDA R0900101 冷凍芝麻湯圓 352；密度：假設值'),
    'mullet_roe': ('烏魚子', D('431'), D('1.05'), True, 'TFDA R7500802 鯔魚卵(加工)(2022年取樣) 431；密度：假設值'),
    'sea_cucumber': ('海參（熟，泡發）', D('32'), D('0.95'), False, 'TFDA J4100101 白海參 32；密度：假設值'),
    'lobster': ('龍蝦（熟）', D('116'), D('0.85'), False, 'TFDA J2101701 日本龍蝦 93 ÷ 約 0.80；密度：假設值'),
    'sakura_shrimp': ('櫻花蝦（熟）', D('97'), D('0.55'), True, 'TFDA J2101901 正櫻蝦(熟) 97；密度：假設值'),
    # ---- everyday foods (2026-12-26, docs/nutrition_model_v0.md section 13) ----
    # Eggs, tofu, beans
    'salted_egg': ('鹹蛋', D('185'), D('1.0'), True, 'TFDA K02141 鴨鹹蛋平均值 185；密度：比照滷蛋'),
    'tea_egg': ('茶葉蛋', D('145'), D('1.0'), True, 'TFDA K01121 茶葉蛋平均值 145；密度：比照滷蛋'),
    'quail_egg': ('鵪鶉蛋／鳥蛋（水煮）', D('163'), D('1.0'), False, 'TFDA K0311101 鵪鶉水煮蛋 163；密度：比照滷蛋'),
    'steamed_egg': ('蒸蛋（茶碗蒸）', D('64'), D('1.0'), True, 'TFDA K01503 蒸蛋平均值 64（市售 32、自己加等重的水蒸 80–82）；密度：假設值'),
    'tamagoyaki': ('玉子燒／厚蛋燒', D('146'), D('0.95'), True, 'TFDA、USDA 都沒有，用日本食品標準成分表（八訂增補 2023 年）12018 厚焼きたまご 146；密度：比照煎蛋'),
    'soft_tofu': ('嫩豆腐', D('53'), D('1.05'), False, 'TFDA R4701201 嫩豆腐 53；密度：USDA 16127 嫩豆腐切塊 1 杯 248 g'),
    'fresh_tofu_skin': ('豆包（生豆皮，沒炸過）', D('209'), D('0.9'), False, 'TFDA R4700401 豆腐皮 209；密度：假設值'),
    'frozen_tofu': ('凍豆腐', D('131'), D('0.7'), False, 'TFDA R4701001 冷凍豆腐 131；密度：假設值，比照油豆腐（孔洞多）'),
    'vegetarian_meat': ('素肉（大豆蛋白）', D('210'), D('0.9'), False, 'TFDA R4800101 素肉（冷藏）210；密度：假設值'),
    'natto': ('納豆', D('211'), D('0.74'), True, 'TFDA 沒有，用 USDA SR Legacy 16113 納豆 211；密度：USDA 1 杯 175 g'),
    # Rice, noodles, bread, snacks
    'mixed_grain_rice': ('五穀飯／十穀飯（熟）', D('189'), D('0.82'), False, 'TFDA A0510301 五穀米（生）358 × 41.0/77.8（和糙米飯同一個換算）；密度：比照糙米飯'),
    'oatmeal': ('燕麥粥（燕麥片煮好的）', D('76'), D('0.99'), False, 'TFDA A0810201 即食燕麥片（乾）406 × 71/379（USDA 8121/8120 煮熟與乾的熱量比）；密度：USDA 8121 1 杯 234 g'),
    'rolled_oats': ('乾燕麥片（沒煮過）', D('406'), D('0.34'), False, 'TFDA A0810201 即食燕麥片（乾）406；密度：USDA 8120 1 杯 81 g'),
    'mee_sua': ('麵線（煮熟）', D('129'), D('0.74'), False, 'TFDA R1900301 麵線（乾）350 × 131/356（USDA 20117/20116 日本素麵煮熟與乾的熱量比）；密度：USDA 20117 1 杯 176 g'),
    'yi_noodles': ('意麵（煮熟）', D('132'), D('0.68'), False, 'TFDA R2001001 意麵（濕，沒煮）290 × 131/288（USDA 20094/20093 新鮮蛋麵煮熟與沒煮的熱量比）；密度：USDA 20110 雞蛋麵 1 杯 160 g'),
    'fried_yi_noodles': ('鍋燒意麵的麵（炸過，泡開）', D('192'), D('0.6'), False, 'TFDA R2000601 鍋燒意麵（乾）479 ÷ 吸水約 2.5 倍（假設，和泡麵一樣）；密度：比照泡麵'),
    'soba': ('蕎麥麵', D('153'), D('0.48'), False, 'TFDA R2001502 蕎麥麵（濕，含水 63%，和煮好的麵相近）153；密度：USDA 20115 蕎麥麵 1 杯 114 g'),
    'mi_tai_mu': ('米苔目', D('121'), D('0.6'), False, 'TFDA R1100601 米苔目 121；密度：比照米粉'),
    'french_bread': ('法國麵包', D('272'), D('0.22'), False, 'TFDA 沒有，用 USDA SR Legacy 18029 法國麵包 272；密度：假設值，比照吐司'),
    'pizza': ('披薩', D('270'), D('0.6'), True, 'TFDA R2600101 披薩（夏威夷）270；密度：USDA 21299 14 吋一個 853 g，厚度假設 1.4 cm'),
    'pan_fried_bun': ('水煎包', D('166'), D('0.65'), True, 'TFDA R2800301 水煎包 166；密度：假設值，比照小籠包'),
    # Sauces and toppings
    'ketchup': ('番茄醬', D('114'), D('1.01'), True, 'TFDA P1003501 蕃茄醬 114；密度：USDA 11935 番茄醬 1 杯 240 g'),
    'soy_paste': ('醬油膏', D('103'), D('1.2'), True, 'TFDA P0700701 醬油膏 103；密度：假設值'),
    'sweet_chili_sauce': ('甜辣醬', D('116'), D('1.1'), True, 'TFDA P1002501 甜辣醬 116；密度：假設值'),
    'shacha_sauce': ('沙茶醬', D('729'), D('1.0'), True, 'TFDA P1001701 沙茶醬 729；密度：假設值'),
    'chili_sauce': ('辣椒醬', D('83'), D('1.1'), True, 'TFDA P1003201 辣椒醬 83；密度：假設值'),
    'miso_paste': ('味噌（醬）', D('215'), D('1.16'), True, 'TFDA P1200101 味噌 215；密度：USDA 16112 味噌 1 杯 275 g'),
    'miso_soup': ('味噌湯（只算湯，料另計）', D('15'), D('1.0'), True, 'TFDA P1200101 味噌 215 × 7%（假設每 100 g 湯放 7 g 味噌，鹽約 0.7%）；密度：比照清湯'),
    'honey': ('蜂蜜', D('304'), D('1.43'), True, 'USDA SR Legacy 19296 蜂蜜 304（TFDA N0700201 春蜜 308，沒有分析鈉、鉀、鈣、鐵）；密度：USDA 1 杯 339 g'),
    'shredded_cheese': ('乳酪絲（焗烤起司）', D('323'), D('1.03'), False, 'TFDA L0500301 刨絲乾酪 323；密度：USDA 1009 融化的起司 1 杯 244 g'),
    'fried_shallots': ('油蔥酥', D('518'), D('0.24'), True, 'TFDA P0200601 油蔥酥 518；密度：比照 USDA 11284 脫水洋蔥片 1/4 杯 14 g'),
    'peanut_powder': ('花生粉', D('516'), D('0.4'), True, 'TFDA C1720101 花生粉 516；密度：比照 USDA 12061 杏仁粉 1 杯 95 g'),
    'white_sesame': ('白芝麻（熟）', D('601'), D('0.61'), True, 'TFDA C1610102 白芝麻（熟，2022 年）601；密度：USDA 12023 芝麻 1 杯 144 g'),
    'chili_pepper': ('辣椒（紅辣椒）', D('80'), D('0.63'), False, 'TFDA E75006 紅辣椒平均值 80；密度：USDA 11819 切碎 1/2 杯 75 g'),
    'ginger': ('薑', D('28'), D('0.41'), False, 'TFDA E1900102 粉薑 28（嫩薑 21、老薑 53）；密度：USDA 11216 薑片 1/4 杯 24 g'),
    'lemon': ('檸檬', D('33'), D('0.9'), False, 'TFDA D3800101 檸檬 33；密度：USDA 9150 果肉 1 杯 212 g'),
    # Pickles and vegetables
    'taiwanese_kimchi': ('台式泡菜', D('59'), D('0.6'), True, 'TFDA R4400101 台式泡菜 59；密度：比照韓式泡菜（假設值）'),
    'preserved_radish': ('菜脯（蘿蔔乾）', D('58'), D('0.75'), False, 'TFDA E0420101 蘿蔔乾 58（買來的狀態，沒有扣掉下鍋前洗掉的鹽）；密度：比照酸菜（假設值）'),
    'snow_cabbage': ('雪裡紅', D('20'), D('0.65'), False, 'TFDA E3800402 雪裡蕻（新鮮的）20；密度：比照葉菜類（假設值）'),
    'braised_bamboo': ('筍絲／筍乾（滷）', D('21'), D('0.51'), False, 'TFDA E1100101 熟桂竹筍 21；密度：USDA 11027 熟竹筍 1 杯 120 g'),
    'daylily': ('金針花', D('40'), D('0.65'), False, 'TFDA E5900101 金針菜（新鮮的）40；密度：比照葉菜類（假設值）'),
    'yellow_chives': ('韭黃', D('16'), D('0.65'), False, 'TFDA E2600301 韮黃 16；密度：比照葉菜類（假設值）'),
    'green_garlic': ('蒜苗（青蒜）', D('33'), D('0.44'), False, 'TFDA E2100201 青蒜 33；密度：USDA 11247 熟韭蔥 1/4 杯 26 g'),
    # Seafood, offal
    'chikuwa': ('竹輪', D('107'), D('0.9'), False, 'TFDA、USDA 都沒有，用日本食品標準成分表（八訂增補 2023 年）10381 焼き竹輪 107；密度：假設值（中間是空的）'),
    'fish_roe': ('魚卵（熟）', D('184'), D('0.95'), False, 'TFDA J0700301 鮸魚卵（加工，熟）184；密度：USDA 15072 魚卵 1 大匙 14 g'),
    'dried_tiny_shrimp': ('蝦皮', D('155'), D('0.2'), False, 'TFDA J2300101 蝦皮（乾貨）155；密度：假設值（又薄又鬆）'),
    'pork_skin': ('豬皮（滷）', D('491'), D('0.95'), False, 'TFDA I0320301 豬皮（生，帶皮下脂肪）491；燉滷會吸水，比照雞腳不除產率；密度：假設值'),
    'pork_small_intestine': ('粉腸（豬小腸，熟）', D('248'), D('0.95'), False, 'TFDA I0322001 豬空腸（俗名粉腸，生）186 ÷ 約 0.75；密度：比照豬大腸（假設值）'),
    'beef_tongue': ('牛舌（熟）', D('284'), D('0.95'), False, 'TFDA 沒有，用 USDA SR Legacy 13340 水煮牛舌 284；密度：比照豬舌（假設值）'),
}

# Protein, fat, carbohydrate g per 100 g as eaten (same TFDA rows as above; cooked meat = raw / the same yield).
MACROS = {
    'cooked_rice': (D('3.1'), D('0.3'), D('41.0')),
    'noodles': (D('5.5'), D('1.8'), D('31.2')),
    'instant_noodles': (D('3.8'), D('9.8'), D('21.4')),
    'rice_noodles': (D('2.0'), D('0.3'), D('25.0')),       # assumption, like its energy value
    'leafy_vegetable': (D('2.0'), D('0.3'), D('3.3')),
    'gourd_vegetable': (D('1.1'), D('0.1'), D('3.9')),
    'pickles': (D('3.0'), D('0.5'), D('18.1')),
    'egg': (D('14.0'), D('11.2'), D('1.4')),
    'braised_egg': (D('16.6'), D('11.1'), D('3.1')),
    'tofu': (D('8.5'), D('3.4'), D('6.0')),
    'dried_tofu': (D('18.3'), D('8.6'), D('4.8')),
    'chicken': (D('22.4'), D('12.9'), D('0.4')),
    'chicken_cutlet': (D('20.4'), D('21.1'), D('0.0')),
    'pork': (D('24.9'), D('19.5'), D('0')),
    'braised_pork_mince': (D('9.5'), D('38.1'), D('4.2')),
    'beef': (D('28.3'), D('8.6'), D('0.0')),
    'fish': (D('24.3'), D('5.0'), D('0.4')),
    'thick_soup': (D('2.5'), D('3.7'), D('9.0')),         # assumption, like its energy value
    'clear_broth': (D('1.5'), D('0.3'), D('0.2')),
    'meatball_bawan': (D('3.1'), D('1.6'), D('27.3')),
    'pancake_skin': (D('5.7'), D('3.7'), D('43.7')),
    'batter_coating': (D('8.3'), D('1.7'), D('71.0')),
    # Fruit (raw, edible part)
    'banana': (D('1.5'), D('0.1'), D('22.1')),
    'guava': (D('0.7'), D('0.1'), D('10.2')),
    'apple': (D('0.2'), D('0.1'), D('13.9')),
    'orange': (D('0.8'), D('0.2'), D('11.3')),
    'watermelon': (D('0.8'), D('0.1'), D('8')),
    'papaya': (D('0.6'), D('0.1'), D('9.9')),
    'pineapple': (D('0.7'), D('0.1'), D('13.6')),
    'grapes': (D('0.5'), D('0.3'), D('16.6')),
    'mango': (D('0.6'), D('0.2'), D('13')),
    'kiwi': (D('1.1'), D('0.3'), D('14')),
    'dragon_fruit': (D('1.1'), D('0.2'), D('12.3')),
    'cherry_tomato': (D('0.9'), D('0.2'), D('7.4')),
    'tangerine': (D('0.8'), D('0.2'), D('10')),
    'strawberry': (D('1'), D('0.2'), D('9.3')),
    # Drinks (added sugar comes from the sweetness method drink_*)
    'tea': (D('0.1'), D('0'), D('0')),
    'black_coffee': (D('0.2'), D('0.1'), D('0.3')),
    'milk': (D('3.1'), D('3.6'), D('4.8')),
    'milk_tea': (D('0.3'), D('2.8'), D('4.6')),
    'fresh_milk_tea': (D('2'), D('1.4'), D('1.4')),
    'soy_milk': (D('3.6'), D('1.9'), D('0.7')),
    'tapioca_pearls': (D('0.1'), D('0'), D('34.5')),
    'orange_juice': (D('0.6'), D('0.3'), D('10.7')),
    'cola': (D('0'), D('0'), D('12.8')),
    'yogurt': (D('3.1'), D('3.3'), D('13.6')),
    'ice': (D('0'), D('0'), D('0')),
    # Bread and breakfast
    'toast': (D('9.5'), D('6.3'), D('48.6')),
    'burger_bun': (D('9.1'), D('7.4'), D('54.9')),
    'croissant': (D('7.3'), D('26.1'), D('47.1')),
    'ham': (D('16.5'), D('4.9'), D('9')),
    'bacon': (D('13.5'), D('35.6'), D('0')),
    'cheese_slice': (D('18.3'), D('23.7'), D('5.9')),
    'chicken_nuggets': (D('15.3'), D('12.9'), D('12.6')),
    'french_fries': (D('2.2'), D('4.5'), D('25.5')),
    'radish_cake': (D('2.2'), D('2.3'), D('20.4')),
    # Meat, seafood, sauces
    'pork_loin': (D('25.6'), D('19.2'), D('0')),
    'pork_belly': (D('19.9'), D('43.9'), D('0.7')),
    'salmon': (D('25.3'), D('18.6'), D('0')),
    'milkfish': (D('27.3'), D('11.9'), D('0.3')),
    'shrimp': (D('26.6'), D('1.1'), D('0')),
    'squid': (D('15.3'), D('0.8'), D('4.6')),
    'fish_cake': (D('12.4'), D('4.7'), D('21')),
    'pork_meatball': (D('16.6'), D('20.3'), D('0')),
    'sausage': (D('17'), D('26.3'), D('12.3')),
    'curry_sauce': (D('0.9'), D('5.3'), D('7')),
    'gravy_sauce': (D('1.2'), D('0.8'), D('8.0')),
    # Vegetables (raw values; cooking oil and salt come from the method)
    'carrot': (D('1.1'), D('0.1'), D('8.9')),
    'broccoli': (D('3.4'), D('0.4'), D('6.5')),
    'bean_sprouts': (D('2.3'), D('0.2'), D('4.1')),
    'mushroom': (D('2.8'), D('0.2'), D('7.7')),
    'eggplant': (D('1.2'), D('0.2'), D('5.3')),
    'corn': (D('3.3'), D('2.5'), D('17.8')),
    'potato': (D('2.3'), D('0'), D('14.9')),
    'sweet_potato': (D('1.3'), D('0.2'), D('27.8')),
    'pumpkin': (D('1.9'), D('0.2'), D('17.3')),
    'onion': (D('1'), D('0.2'), D('9.5')),
    'tomato': (D('0.8'), D('0.1'), D('4.1')),
    'kelp': (D('0.7'), D('0.1'), D('4.2')),
    # Staples
    'brown_rice': (D('3.9'), D('1.2'), D('40.4')),
    'dumplings': (D('7.2'), D('10.1'), D('28.9')),
    'steamed_bun': (D('8.1'), D('1.2'), D('51.3')),
    'meat_bun': (D('7.6'), D('9.2'), D('38.2')),
    # Bread, breakfast, spreads and snacks (2026-11-26, second batch)
    'scallion_pancake': (D('8.3'), D('9.3'), D('46.9')),
    'tortilla': (D('8.2'), D('8'), D('49.4')),
    'bagel': (D('10.6'), D('1.3'), D('52.4')),
    'hot_dog': (D('15.9'), D('21.4'), D('4.6')),
    'burger_patty': (D('14.4'), D('18.5'), D('6.3')),
    'tuna': (D('10'), D('24.1'), D('0.9')),
    'pork_floss': (D('33'), D('28.3'), D('31.6')),
    'mayonnaise': (D('1.9'), D('61.7'), D('16.8')),
    'peanut_butter': (D('24'), D('54.3'), D('17.9')),
    'jam': (D('0.6'), D('0.8'), D('61.5')),
    'chocolate_spread': (D('2'), D('0.8'), D('65.4')),
    'butter': (D('0.4'), D('79.6'), D('2.7')),
    'condensed_milk': (D('7.5'), D('7.8'), D('56.2')),
    'milk_spread': (D('6.7'), D('46.5'), D('37.6')),
    'youtiao': (D('10.1'), D('40.2'), D('37.3')),
    'croquette': (D('3.6'), D('2.3'), D('19.8')),
    'onion_rings': (D('4'), D('11'), D('41.4')),
    'sweet_bread': (D('9.2'), D('15.4'), D('50.7')),
    'cake': (D('5.4'), D('19.1'), D('28.1')),
    'cookies': (D('6.3'), D('26.1'), D('63.7')),
    'potato_chips': (D('5.2'), D('34.3'), D('55.8')),
    'chocolate': (D('9.4'), D('32.6'), D('54')),
    'ice_cream': (D('2.5'), D('9.1'), D('22.6')),
    'rice_ball': (D('5.9'), D('17.6'), D('38.3')),
    'onigiri': (D('5.8'), D('5.5'), D('36.6')),
    'sticky_rice': (D('6.6'), D('8.6'), D('35.5')),
    # Meat, seafood, eggs and blood products
    'chicken_breast': (D('31.1'), D('2.5'), D('0.8')),
    'duck': (D('19.2'), D('32.7'), D('4.5')),
    'char_siu': (D('17.2'), D('13.1'), D('16.5')),
    'beef_slices': (D('25.5'), D('24.9'), D('0')),
    'beef_tendon': (D('21.1'), D('2.8'), D('2.6')),
    'pork_liver': (D('27.7'), D('7.1'), D('2.3')),
    'mackerel': (D('16.5'), D('37.8'), D('0')),
    'clam': (D('9.5'), D('0.6'), D('3.4')),
    'fish_ball': (D('12.8'), D('6.7'), D('12')),
    'duck_blood': (D('6'), D('0.3'), D('0')),
    'pig_blood_cake': (D('8.6'), D('0.9'), D('37.8')),
    'century_egg': (D('12.5'), D('8.1'), D('3')),
    'wonton': (D('6.5'), D('7.9'), D('11.9')),
    # Tofu, beans and nuts
    'fried_tofu_skin': (D('19.2'), D('32.4'), D('4.9')),
    'fried_tofu': (D('12.7'), D('13.3'), D('0')),
    'baiye_tofu': (D('13.4'), D('13.1'), D('6.3')),
    'edamame': (D('14.6'), D('3.3'), D('12.5')),
    'peanuts': (D('28.8'), D('45.4'), D('19.1')),
    'red_beans': (D('8.1'), D('0.2'), D('23.9')),
    'mung_beans': (D('6.9'), D('0.3'), D('19.1')),
    'job_tears': (D('5.2'), D('2.5'), D('23.2')),
    # Vegetables
    'cucumber': (D('0.8'), D('0.1'), D('3.1')),
    'daikon': (D('0.5'), D('0.1'), D('3.9')),
    'bell_pepper': (D('1'), D('0.4'), D('5.9')),
    'wood_ear': (D('0.9'), D('0.1'), D('8.8')),
    'taro': (D('1.1'), D('0'), D('24.8')),
    'kimchi': (D('2'), D('0.4'), D('5.8')),
    'green_beans': (D('1.7'), D('0.2'), D('5.3')),
    'bamboo_shoot': (D('1.7'), D('0.2'), D('4.7')),
    # Staples and noodles
    'pasta': (D('5.8'), D('0.9'), D('30.9')),
    'udon': (D('3.4'), D('0.3'), D('28.2')),
    'glass_noodles': (D('0'), D('0'), D('25')),
    'flat_rice_noodles': (D('1.1'), D('0.9'), D('29.2')),
    'rice_cake': (D('3.9'), D('0.6'), D('49.7')),
    'sweet_bun': (D('7'), D('2.4'), D('51.5')),
    'congee': (D('4.9'), D('2.8'), D('9.1')),
    # Sauces
    'coconut_milk': (D('1.1'), D('23.1'), D('0')),
    'tomato_sauce': (D('3.2'), D('2.5'), D('8.9')),
    'cream_sauce': (D('1.2'), D('3.2'), D('6.8')),
    'pesto': (D('0.9'), D('5.4'), D('7.7')),
    'black_pepper_sauce': (D('2.5'), D('0.5'), D('25.5')),
    'mushroom_sauce': (D('1.5'), D('2.4'), D('7.7')),
    'sesame_paste': (D('21.7'), D('52.4'), D('21.2')),
    # Drinks
    'rice_milk': (D('0.6'), D('0.5'), D('13.7')),
    'winter_melon_tea': (D('0'), D('0'), D('8.3')),
    'sugarcane_juice': (D('0.5'), D('0.2'), D('20.2')),
    'apple_juice': (D('0.1'), D('0.2'), D('12.2')),
    'yakult': (D('1.1'), D('0.1'), D('15.8')),
    'cocoa_milk': (D('2.1'), D('2.7'), D('11.6')),
    'oat_milk': (D('1'), D('0.8'), D('8.1')),
    'sports_drink': (D('0.1'), D('0'), D('7')),
    'diet_soda': (D('0'), D('0'), D('0.3')),
    'water': (D('0'), D('0'), D('0')),
    # Desserts and toppings (sugar syrup comes from the method sweet_soup)
    'jelly_topping': (D('0.3'), D('0.2'), D('4.1')),
    'pudding': (D('2.3'), D('3.5'), D('17.3')),
    'douhua': (D('3.2'), D('1.9'), D('2.1')),
    'taro_balls': (D('0.9'), D('0.2'), D('52.1')),
    'cream': (D('2'), D('39.1'), D('0')),
    # ---- meats (2026-11-26, docs/nutrition_model_v0.md section 9) ----
    'chicken_thigh': (D('26.4'), D('11.9'), D('0')),
    'chicken_wing': (D('24.4'), D('19.5'), D('0')),
    'chicken_skin': (D('15.6'), D('57.9'), D('0')),
    'chicken_gizzard': (D('22.1'), D('2.7'), D('0.4')),
    'chicken_heart': (D('17.7'), D('19.7'), D('0.1')),
    'chicken_liver': (D('25.1'), D('4.7'), D('3.6')),
    'chicken_feet': (D('20.7'), D('13.3'), D('1.2')),
    'turkey': (D('28.1'), D('7.5'), D('0')),
    'pork_shoulder': (D('22'), D('33.1'), D('0')),
    'pork_jowl': (D('22.9'), D('31.1'), D('1.1')),
    'pork_lean': (D('28.1'), D('4.5'), D('0.4')),
    'pork_tenderloin': (D('28.1'), D('7.2'), D('0')),
    'pork_ribs': (D('24'), D('31.1'), D('0')),
    'pork_knuckle': (D('28.4'), D('15.4'), D('0')),
    'pork_intestine': (D('8.8'), D('25.2'), D('2.5')),
    'pork_stomach': (D('16'), D('7.6'), D('2.7')),
    'pig_blood': (D('6.3'), D('0.3'), D('0.5')),
    'pork_kidney': (D('20'), D('2.5'), D('2.3')),
    'pork_heart': (D('18.1'), D('10.4'), D('1.3')),
    'pork_ear': (D('32.3'), D('17.1'), D('1.2')),
    'pork_tongue': (D('24.7'), D('15.7'), D('0')),
    'beef_brisket': (D('26.5'), D('23.2'), D('0.6')),
    'beef_steak': (D('29.7'), D('14.8'), D('0.8')),
    'beef_short_rib': (D('24.4'), D('34.3'), D('0')),
    'beef_tripe': (D('15.2'), D('1.1'), D('0.1')),
    'lamb': (D('25.1'), D('15.3'), D('0.1')),
    'goose': (D('20.8'), D('17.9'), D('3.2')),
    'duck_wing': (D('30.4'), D('10.8'), D('0')),
    'duck_gizzard': (D('27.3'), D('1.5'), D('0.4')),
    'duck_intestine': (D('18.4'), D('5.2'), D('0')),
    'jerky': (D('34.5'), D('6'), D('36')),
    'chinese_bacon': (D('18.5'), D('49'), D('2.4')),
    'luncheon_meat': (D('13.4'), D('26.6'), D('4.6')),
    # ---- seafood (2026-11-26, docs/nutrition_model_v0.md section 10) ----
    'tilapia': (D('23.4'), D('3.3'), D('1.3')),
    'cod': (D('15.8'), D('26'), D('0')),
    'saury': (D('23.5'), D('27.3'), D('5.1')),
    'hairtail': (D('24.5'), D('2.5'), D('0')),
    'swordfish': (D('32.5'), D('0'), D('1')),
    'sea_bass': (D('24'), D('4'), D('1')),
    'pomfret': (D('21'), D('7.3'), D('1.4')),
    'milkfish_belly': (D('21.8'), D('37'), D('0')),
    'spanish_mackerel': (D('24.1'), D('13'), D('1.9')),
    'salmon_sashimi': (D('19.6'), D('15.3'), D('0')),
    'tuna_sashimi': (D('23.3'), D('0.1'), D('0')),
    'eel': (D('25'), D('18.7'), D('0.9')),
    'whitebait': (D('26.2'), D('1.3'), D('1')),
    'dried_small_fish': (D('69.2'), D('4.4'), D('0')),
    'shishamo': (D('17.6'), D('11.8'), D('0.5')),
    'oyster': (D('11.3'), D('1.5'), D('2.3')),
    'oyster_omelette': (D('4.9'), D('10.4'), D('19.7')),
    'crab': (D('26.1'), D('4.5'), D('8.1')),
    'crab_stick': (D('9.3'), D('0.7'), D('18.6')),
    'scallop': (D('15.9'), D('0.5'), D('2.1')),
    'mussel': (D('22.3'), D('2.8'), D('3.3')),
    'octopus': (D('16.3'), D('0.8'), D('1.1')),
    'small_squid': (D('20'), D('0.5'), D('2')),
    'squid_ball': (D('12.7'), D('7'), D('13')),
    'shrimp_ball': (D('10.8'), D('2.3'), D('14.7')),
    'kamaboko': (D('10'), D('2'), D('17.6')),
    'dried_shrimp': (D('57.1'), D('2.2'), D('0')),
    # ---- vegetables (2026-12-23, docs/nutrition_model_v0.md section 11) ----
    'cauliflower': (D('1.8'), D('0.1'), D('4.5')),
    'baby_broccoli': (D('3'), D('0.5'), D('5.1')),
    'asparagus': (D('2.7'), D('0.2'), D('3.5')),
    'water_bamboo': (D('1.3'), D('0.2'), D('4')),
    'baby_corn': (D('1.8'), D('0.2'), D('7')),
    'celery': (D('0.8'), D('0.1'), D('3.1')),
    'burdock': (D('2.5'), D('0.4'), D('19.1')),
    'lotus_root': (D('2'), D('0.2'), D('13.5')),
    'chinese_yam': (D('2.8'), D('0.1'), D('17.8')),
    'kohlrabi': (D('1.6'), D('0.2'), D('3.6')),
    'water_chestnut': (D('1.2'), D('0.2'), D('10.1')),
    'beetroot': (D('1.2'), D('0'), D('8.6')),
    'cabbage': (D('1.3'), D('0.1'), D('4.8')),
    'red_cabbage': (D('1.5'), D('0.2'), D('5.9')),
    'napa_cabbage': (D('1.2'), D('0.3'), D('2.9')),
    'small_pak_choi': (D('1.2'), D('0.1'), D('2.4')),
    'bok_choy': (D('1.2'), D('0.1'), D('2.2')),
    'water_spinach': (D('1.7'), D('0.2'), D('3.5')),
    'spinach': (D('2.2'), D('0.3'), D('2.4')),
    'sweet_potato_leaves': (D('3.2'), D('0.3'), D('4.4')),
    'yu_choy': (D('1.3'), D('0.1'), D('2.2')),
    'leaf_lettuce': (D('1.1'), D('0.3'), D('2.8')),
    'iceberg_lettuce': (D('0.7'), D('0.1'), D('2.8')),
    'gai_lan': (D('1.7'), D('0.3'), D('3.2')),
    'amaranth': (D('2.25'), D('0.3'), D('2.95')),
    'garland_chrysanthemum': (D('1.7'), D('0.3'), D('2.2')),
    'mustard_greens': (D('1.5'), D('0.2'), D('3.5')),
    'chayote_shoots': (D('3.3'), D('0.2'), D('3.5')),
    'water_snowflake': (D('1.1'), D('0.3'), D('3.1')),
    'garlic_chives': (D('1.9'), D('0.4'), D('3.9')),
    'gynura': (D('2.1'), D('0.4'), D('3.5')),
    'pea_shoots': (D('3.7'), D('0.5'), D('4.4')),
    'luffa': (D('1.1'), D('0.1'), D('3.9')),
    'winter_melon': (D('0.4'), D('0.1'), D('2.4')),
    'bitter_melon': (D('0.9'), D('0.1'), D('4.1')),
    'zucchini': (D('1.85'), D('0.05'), D('2.25')),
    'large_cucumber': (D('0.7'), D('0.1'), D('2.9')),
    'chayote': (D('0.7'), D('0.2'), D('4.5')),
    'bottle_gourd': (D('0.5'), D('0.1'), D('4')),
    'snow_peas': (D('2.9'), D('0.2'), D('7.1')),
    'sugar_snap_peas': (D('3'), D('0.2'), D('7.4')),
    'green_peas': (D('6.1'), D('0.6'), D('17.1')),
    'long_beans': (D('2.4'), D('0.1'), D('6.2')),
    'lima_beans': (D('7.8'), D('0.4'), D('20.1')),
    'soybean_sprouts': (D('5.3'), D('1.6'), D('5')),
    'okra': (D('2.1'), D('0.1'), D('7.5')),
    'shiitake': (D('3'), D('0.1'), D('7.6')),
    'enoki': (D('2.6'), D('0.3'), D('7.2')),
    'king_oyster_mushroom': (D('2.7'), D('0.2'), D('8.3')),
    'shimeji': (D('2.9'), D('0.1'), D('5.3')),
    'oyster_mushroom': (D('3.3'), D('0.1'), D('4.6')),
    'button_mushroom': (D('3'), D('0.2'), D('3.8')),
    'white_fungus': (D('1.1'), D('0'), D('7.2')),
    'wakame': (D('3'), D('0.6'), D('9.1')),
    'nori': (D('28.1'), D('0.9'), D('47.9')),
    # ---- TFND 2025 UPDATE1 expansion (2026-12-25, docs/nutrition_model_v0.md section 12) ----
    'mountain_fern': (D('3'), D('0.2'), D('4.4')),
    'vegetable_fern': (D('3.1'), D('0.8'), D('3.2')),
    'malabar_spinach': (D('2.2'), D('0.3'), D('3.5')),
    'madeira_vine': (D('1.6'), D('0.5'), D('3.2')),
    'scallion': (D('1.3'), D('0.2'), D('6.6')),
    'alfalfa_sprouts': (D('3.2'), D('0.2'), D('2.5')),
    'red_bell_pepper': (D('1.1'), D('0.4'), D('7')),
    'yellow_bell_pepper': (D('0.8'), D('0.3'), D('6')),
    'thai_basil': (D('2.9'), D('0.3'), D('4.4')),
    'cilantro': (D('2.3'), D('0.3'), D('4.5')),
    'garlic': (D('6.7'), D('0.2'), D('26.4')),
    'jicama': (D('0.7'), D('0.1'), D('6.8')),
    'water_caltrop': (D('4.1'), D('0.3'), D('24.1')),
    'straw_mushroom': (D('3.5'), D('0.3'), D('5.1')),
    'maitake': (D('1.4'), D('0.1'), D('5.8')),
    'abalone_mushroom': (D('1.7'), D('0.2'), D('4')),
    'golden_oyster_mushroom': (D('4'), D('0.2'), D('5.2')),
    'lions_mane_mushroom': (D('2.1'), D('0.2'), D('5.9')),
    'wax_apple': (D('0.4'), D('0.3'), D('10')),
    'sugar_apple': (D('2.2'), D('0.1'), D('26.6')),
    'passion_fruit': (D('2'), D('2.2'), D('21.3')),
    'melon': (D('0.9'), D('0.1'), D('7.2')),
    'pear': (D('0.5'), D('0.1'), D('9.4')),
    'peach': (D('0.9'), D('0.2'), D('9.7')),
    'lychee': (D('1'), D('0.2'), D('16.5')),
    'longan': (D('1.1'), D('0.4'), D('18')),
    'pomelo': (D('0.6'), D('0'), D('12.7')),
    'grapefruit': (D('0.7'), D('0.3'), D('8.9')),
    'avocado': (D('1.6'), D('3.7'), D('7.9')),
    'blueberry': (D('0.5'), D('0.3'), D('13.6')),
    'starfruit': (D('0.5'), D('0.1'), D('8.2')),
    'jujube': (D('1.1'), D('0.1'), D('10.7')),
    'persimmon': (D('0.5'), D('0.1'), D('15.2')),
    'mulberry': (D('1.1'), D('0.4'), D('7')),
    'almonds': (D('21.9'), D('49.8'), D('23.2')),
    'walnuts': (D('15.4'), D('67.9'), D('11.2')),
    'cashews': (D('18.3'), D('45.5'), D('30.3')),
    'pistachios': (D('22.4'), D('52.7'), D('20.1')),
    'macadamia': (D('7.5'), D('71.6'), D('18.2')),
    'chia_seeds': (D('21.7'), D('31.8'), D('34.8')),
    'flax_seeds': (D('20.8'), D('40.3'), D('28.1')),
    'black_sesame': (D('20.7'), D('51.8'), D('21.1')),
    'low_fat_milk': (D('3.3'), D('1.1'), D('5')),
    'black_soy_milk': (D('3.2'), D('1.9'), D('1.6')),
    'potsticker': (D('7.8'), D('11.3'), D('26.2')),
    'xiaolongbao': (D('9.6'), D('15.5'), D('15.9')),
    'shaobing': (D('9.1'), D('9.1'), D('51.1')),
    'chive_box': (D('7.5'), D('12.1'), D('19.5')),
    'shumai': (D('9.9'), D('9.7'), D('15.3')),
    'zongzi': (D('8.2'), D('8.8'), D('30.7')),
    'pickled_mustard': (D('0.8'), D('0.3'), D('3.2')),
    'zha_cai': (D('1.3'), D('0.4'), D('4.6')),
    'peanut_gluten': (D('11'), D('11.1'), D('15.5')),
    'seitan_roll': (D('20.6'), D('1.9'), D('9.7')),
    'sesame_tangyuan': (D('4.8'), D('16.3'), D('46.7')),
    'mullet_roe': (D('38.9'), D('28.7'), D('4.4')),
    'sea_cucumber': (D('7.4'), D('0.1'), D('0')),
    'lobster': (D('26.9'), D('0.1'), D('1.3')),
    'sakura_shrimp': (D('19.6'), D('1.4'), D('0')),
    # ---- everyday foods (2026-12-26, docs/nutrition_model_v0.md section 13) ----
    # Eggs, tofu, beans
    'salted_egg': (D('13.3'), D('14.1'), D('1.1')),
    'tea_egg': (D('13.7'), D('9.1'), D('2.2')),
    'quail_egg': (D('12.3'), D('12.1'), D('0')),
    'steamed_egg': (D('5.3'), D('4.6'), D('2.2')),
    'tamagoyaki': (D('10.5'), D('9.2'), D('6.5')),
    'soft_tofu': (D('4.9'), D('3'), D('1.6')),
    'fresh_tofu_skin': (D('25.3'), D('11'), D('2.4')),
    'frozen_tofu': (D('12.9'), D('7.1'), D('3.9')),
    'vegetarian_meat': (D('23.9'), D('10.1'), D('6')),
    'natto': (D('19.4'), D('11'), D('12.7')),
    # Rice, noodles, bread, snacks
    'mixed_grain_rice': (D('4.6'), D('1.5'), D('38.4')),
    'oatmeal': (D('2.2'), D('1.8'), D('12.7')),
    'rolled_oats': (D('11.9'), D('9.6'), D('67.9')),
    'mee_sua': (D('4.3'), D('0.6'), D('26.6')),
    'yi_noodles': (D('4.6'), D('0.5'), D('27.3')),
    'fried_yi_noodles': (D('4'), D('9.1'), D('23.4')),
    'soba': (D('6.3'), D('1.5'), D('28.6')),
    'mi_tai_mu': (D('0.6'), D('0.1'), D('29.6')),
    'french_bread': (D('10.8'), D('2.4'), D('51.9')),
    'pizza': (D('12'), D('8.7'), D('35.9')),
    'pan_fried_bun': (D('4.3'), D('5.4'), D('25.2')),
    # Sauces and toppings
    'ketchup': (D('1.6'), D('0.1'), D('26.7')),
    'soy_paste': (D('6.8'), D('0.1'), D('19')),
    'sweet_chili_sauce': (D('1'), D('0'), D('28.1')),
    'shacha_sauce': (D('10.2'), D('71.8'), D('10.4')),
    'chili_sauce': (D('2.6'), D('2.9'), D('11.5')),
    'miso_paste': (D('10.6'), D('4.5'), D('33.1')),
    'miso_soup': (D('0.7'), D('0.3'), D('2.3')),
    'honey': (D('0.3'), D('0'), D('82.4')),
    'shredded_cheese': (D('25.1'), D('22.6'), D('4.4')),
    'fried_shallots': (D('7.4'), D('28.8'), D('57.1')),
    'peanut_powder': (D('28.5'), D('33.8'), D('33')),
    'white_sesame': (D('21.7'), D('52.4'), D('21.2')),
    'chili_pepper': (D('3.6'), D('0.9'), D('16.4')),
    'ginger': (D('1'), D('0.3'), D('6.1')),
    'lemon': (D('0.7'), D('0.5'), D('7.4')),
    # Pickles and vegetables
    'taiwanese_kimchi': (D('0.9'), D('0.3'), D('13.1')),
    'preserved_radish': (D('2.2'), D('1.2'), D('10.8')),
    'snow_cabbage': (D('1.5'), D('0.2'), D('3.8')),
    'braised_bamboo': (D('2.1'), D('0.2'), D('3.5')),
    'daylily': (D('2.4'), D('0.5'), D('7.4')),
    'yellow_chives': (D('1.5'), D('0.1'), D('2.9')),
    'green_garlic': (D('2.1'), D('0.3'), D('6.4')),
    # Seafood, offal
    'chikuwa': (D('13.2'), D('0.4'), D('13.3')),
    'fish_roe': (D('21.9'), D('10.1'), D('3.6')),
    'dried_tiny_shrimp': (D('33.6'), D('1.3'), D('2.7')),
    'pork_skin': (D('22.1'), D('44'), D('0')),
    'pork_small_intestine': (D('14.5'), D('20.5'), D('11.5')),
    'beef_tongue': (D('19.3'), D('22.3'), D('0')),
}

# Other nutrients: (key, name, unit, display step), in the order of the MICROS tuples.
NUTRIENTS = (('fiber_g', '膳食纖維', 'g', D('0.1')), ('sugar_g', '糖', 'g', D('0.1')),
             ('sat_fat_g', '飽和脂肪', 'g', D('0.1')), ('cholesterol_mg', '膽固醇', 'mg', D('1')),
             ('sodium_mg', '鈉', 'mg', D('1')), ('potassium_mg', '鉀', 'mg', D('1')),
             ('calcium_mg', '鈣', 'mg', D('1')), ('iron_mg', '鐵', 'mg', D('0.1')))

# Per 100 g as eaten, from the TFDA open data set (食品營養成分資料集, data.gov.tw 8543) for the same rows and
# conversions as INGREDIENTS; MICRO_NOTES says how each blank TFDA cell was handled. None = no TFDA value.
# (fibre g, sugar g, saturated fat g, cholesterol mg, sodium mg, potassium mg, calcium mg, iron mg)
MICROS = {
    'cooked_rice': (D('0.6'), D('0.05'), D('0.1'), D('0'), D('2'), D('40'), D('1'), D('0.2')),
    'noodles': (D('0.6'), D('0.72'), D('0.3'), D('0'), D('67'), D('49'), D('12'), D('0.4')),
    'instant_noodles': (D('0.72'), D('0.64'), D('4.96'), D('0'), D('830.8'), D('74.4'), D('5.2'), D('0.6')),
    'rice_noodles': (D('0.31'), None, None, D('0'), D('61'), D('2.5'), D('0.9'), D('0.3')),
    'leafy_vegetable': (D('1.93'), D('0.9'), D('0.07'), D('0'), D('72.3'), D('266.3'), D('67.3'), D('2.2')),
    'gourd_vegetable': (D('1'), D('2.1'), D('0.1'), D('0'), D('0'), D('117'), D('10'), D('0.2')),
    'pickles': (D('1.5'), D('14.5'), D('0.1'), D('0'), D('1530.5'), D('116'), D('20.5'), D('2.3')),
    'egg': (D('0'), D('0.2'), D('3.8'), D('449'), D('151'), D('139'), D('52'), D('3.4')),
    'braised_egg': (D('0'), D('4.3'), D('3.7'), D('411'), D('1278'), D('195'), D('54'), D('2.4')),
    'tofu': (D('0.6'), D('0'), D('1'), D('0'), D('2'), D('180'), D('140'), D('2')),
    'dried_tofu': (D('2.6'), D('0.4'), D('1.4'), D('0'), D('549'), D('45'), D('287'), D('6.2')),
    'chicken': (D('0'), D('0'), D('3.87'), D('117.3'), D('145.3'), D('317.3'), D('10.7'), D('1.9')),
    'chicken_cutlet': (D('0'), D('0'), D('6.67'), D('100'), D('101.3'), D('317.3'), D('10.7'), D('1.3')),
    'pork': (D('0'), D('0'), D('7.2'), D('82.7'), D('77.3'), D('421.3'), D('12'), D('1.1')),
    'braised_pork_mince': (None, None, D('14.2'), D('109'), D('941'), D('294'), D('9'), D('1.3')),
    'beef': (D('0'), D('0'), D('3.71'), D('108.6'), D('112.9'), D('425.7'), D('11.4'), D('4.3')),
    'fish': (D('0'), D('0'), D('2'), D('80'), D('57.5'), D('560'), D('7.5'), D('1')),
    'thick_soup': (D('0.23'), D('0.4'), D('1.33'), D('12.5'), None, D('25.5'), D('52.8'), D('0.3')),
    'clear_broth': (D('0'), D('0'), D('0.1'), D('3'), D('24'), D('46'), D('2'), D('0.1')),
    'meatball_bawan': (D('0.3'), D('2'), D('0.6'), D('8'), D('217'), D('49'), D('9'), D('0.9')),
    'pancake_skin': (D('1.3'), D('4.4'), D('1.4'), D('4'), D('291'), D('77'), D('15'), D('0.7')),
    'batter_coating': (D('6.2'), None, D('0.6'), D('0'), D('3790'), D('220'), D('19'), D('2.7')),
    # Fruit (raw, edible part)
    'banana': (D('1.6'), D('18'), D('0'), D('0'), D('0'), D('368'), D('5'), D('0.4')),
    'guava': (D('3.5'), D('5.5'), D('0.1'), D('0'), D('1'), D('160'), D('8'), D('0.1')),
    'apple': (D('1.3'), D('11.1'), D('0'), D('0'), D('1'), D('114'), D('4'), D('0.1')),
    'orange': (D('2'), D('9.1'), D('0.1'), D('0'), D('3'), D('149'), D('35'), D('0.2')),
    'watermelon': (D('0.3'), D('7.5'), D('0'), D('0'), D('1'), D('121'), D('7'), D('0.2')),
    'papaya': (D('1.4'), D('6.2'), D('0'), D('0'), D('3'), D('186'), D('23'), D('0.3')),
    'pineapple': (D('1.1'), D('11.6'), D('0.1'), D('0'), D('0'), D('162'), D('10'), D('0.3')),
    'grapes': (D('0.2'), D('15.6'), D('0.1'), D('0'), D('1'), D('122'), D('5'), D('0.1')),
    'mango': (D('1.2'), D('9.8'), D('0.1'), D('0'), D('5'), D('119'), D('8'), D('0.3')),
    'kiwi': (D('2.7'), D('9.3'), D('0.1'), D('0'), D('3'), D('291'), D('28'), D('0.3')),
    'dragon_fruit': (D('1.3'), D('9.2'), D('0.1'), D('0'), D('0'), D('219'), D('9'), D('0.8')),
    'cherry_tomato': (D('1.7'), D('5.1'), D('0.1'), D('0'), D('6'), D('269'), D('14'), D('0.8')),
    'tangerine': (D('1.5'), D('6.8'), D('0'), D('0'), D('2'), D('74'), D('21'), D('0.3')),
    'strawberry': (D('1.8'), D('6.1'), D('0.1'), D('0'), D('7'), D('199'), D('16'), D('0.3')),
    # Drinks (added sugar comes from the sweetness method drink_*)
    'tea': (D('0'), D('0'), D('0'), D('0'), D('7'), D('15'), D('2'), D('0.1')),
    'black_coffee': (D('0'), D('0'), D('0'), D('0'), D('2'), D('62'), D('2'), D('0.1')),
    'milk': (D('0'), D('4.4'), D('2.5'), D('13'), D('37'), D('147'), D('104'), D('0.1')),
    'milk_tea': (D('0'), D('0.7'), D('2.5'), D('0'), D('25.9'), D('81.2'), D('13.1'), D('0.1')),
    'fresh_milk_tea': (D('0'), D('1.8'), D('1'), D('7'), D('12'), D('62'), D('33'), D('0')),
    'soy_milk': (D('1.3'), D('0.4'), D('0.4'), D('0'), D('2'), D('141'), D('14'), D('0.4')),
    'tapioca_pearls': (D('0.12'), D('0'), D('0'), D('0'), D('5.2'), D('10'), D('17.2'), D('0')),
    'orange_juice': (D('0.3'), D('7.9'), D('0.2'), D('0'), D('8'), D('180'), D('11'), D('0')),
    'cola': (D('0'), D('12.8'), D('0'), D('0'), D('7'), D('0'), D('1'), D('0.1')),
    'yogurt': (D('0'), D('12.2'), D('2.3'), D('13'), D('69'), D('174'), D('103'), D('0.1')),
    'ice': (D('0'), D('0'), D('0'), D('0'), D('0'), D('0'), D('0'), D('0')),
    # Bread and breakfast
    'toast': (D('3'), D('4.5'), D('3.1'), D('7'), D('443'), D('101'), D('23'), D('1.4')),
    'burger_bun': (D('3'), D('4.9'), D('5.2'), D('12'), D('286'), D('131'), D('35'), D('1.2')),
    'croissant': (D('2.1'), D('6.6'), D('14.1'), D('32'), D('360'), D('122'), D('36'), D('0.7')),
    'ham': (None, D('2.2'), D('1.8'), D('33'), D('1006'), D('281'), D('36'), D('1.3')),
    'bacon': (D('0'), D('1.4'), D('13.3'), D('55'), D('610'), D('209'), D('3'), D('0.5')),
    'cheese_slice': (D('0'), D('1.7'), D('17.5'), D('78'), D('1594'), D('70'), D('606'), D('1')),
    'chicken_nuggets': (None, D('2.1'), D('5.5'), D('33'), D('596'), D('200'), D('7'), D('0.6')),
    'french_fries': (D('3.5'), D('0'), D('1.2'), D('0'), D('18'), D('357'), D('11'), D('0.6')),
    'radish_cake': (D('0.9'), D('0'), D('0.8'), D('5'), D('251'), D('31'), D('6'), D('0.4')),
    # Meat, seafood, sauces
    'pork_loin': (D('0'), D('0'), D('7.2'), D('78.7'), D('53.3'), D('453.3'), D('5.3'), D('0.8')),
    'pork_belly': (D('0'), D('0'), D('17.07'), D('92'), D('58.7'), D('349.3'), D('6.7'), D('0.8')),
    'salmon': (D('0'), D('0.13'), D('5'), D('83.8'), D('56.3'), D('418.8'), D('7.5'), D('0.1')),
    'milkfish': (D('0'), D('0'), D('4.13'), D('73.8'), D('51.3'), D('437.5'), D('20'), D('0.8')),
    'shrimp': (D('0'), D('0.13'), D('0.38'), D('213.8'), D('262.5'), D('377.5'), D('106.3'), D('3')),
    'squid': (D('0'), D('0'), D('0.25'), D('241.3'), D('85'), D('101.3'), D('12.5'), D('0.1')),
    'fish_cake': (D('0.2'), D('5.2'), D('1.2'), D('20'), D('684'), D('96'), D('17'), D('0.7')),
    'pork_meatball': (D('0'), D('1.5'), D('7.4'), D('42'), D('580'), D('195'), D('6'), D('0.7')),
    'sausage': (None, D('10.2'), D('10'), D('62'), D('1026'), D('284'), D('2'), D('1.6')),
    'curry_sauce': (D('0.76'), D('1.55'), D('3.1'), D('7.4'), D('647.9'), D('42.2'), D('12.9'), D('0.2')),
    'gravy_sauce': (D('0.1'), D('2.5'), D('0.2'), D('0'), D('600'), D('45'), D('8'), D('0.4')),
    # Vegetables (raw values; cooking oil and salt come from the method)
    'carrot': (D('2.6'), D('6.3'), D('0'), D('0'), D('89'), D('198'), D('27'), D('0.3')),
    'broccoli': (D('2.8'), D('1.8'), D('0.2'), D('0'), D('13'), D('349'), D('30'), D('1.2')),
    'bean_sprouts': (D('1.3'), D('1.3'), D('0'), D('0'), D('16'), D('128'), D('56'), D('0.8')),
    'mushroom': (D('3.07'), D('2.1'), D('0.07'), D('0'), D('2'), D('311.3'), D('1.7'), D('0.6')),
    'eggplant': (D('2.7'), D('2.3'), D('0.1'), D('0'), D('2'), D('221'), D('16'), D('0.4')),
    'corn': (D('4.7'), D('7'), D('0.7'), D('0'), D('2'), D('269'), D('3'), D('0.5')),
    'potato': (D('1.2'), D('0.4'), D('0'), D('0'), D('2'), D('431'), D('10'), D('0.6')),
    'sweet_potato': (D('2.5'), D('4.8'), D('0.1'), D('0'), D('51'), D('276'), D('46'), D('0.3')),
    'pumpkin': (D('2.5'), D('5.4'), D('0.1'), D('0'), D('1'), D('426'), D('14'), D('0.5')),
    'onion': (D('1.4'), D('5.5'), D('0.1'), D('0'), D('2'), D('157'), D('20'), D('0.4')),
    'tomato': (D('1'), D('2.2'), D('0'), D('0'), D('2'), D('217'), D('10'), D('0.3')),
    'kelp': (D('2.5'), D('0'), D('0'), D('0'), D('216'), D('6'), D('80'), D('0.9')),
    # Staples
    'brown_rice': (D('2.37'), D('0.26'), D('0.32'), D('0'), D('1.6'), D('115.9'), D('6.9'), D('0.5')),
    'dumplings': (D('2.1'), D('1'), D('3.5'), D('17'), D('333'), D('114'), D('8'), D('0.8')),
    'steamed_bun': (D('1.1'), None, D('1.4'), D('0'), D('182'), D('66'), D('21'), D('0.4')),
    'meat_bun': (D('1.5'), D('6.4'), D('3.5'), D('14'), D('230'), D('114'), D('19'), D('0.7')),
    # Bread, breakfast, spreads and snacks (2026-11-26, second batch)
    'scallion_pancake': (D('2.4'), D('2.3'), D('1.9'), D('6'), D('257'), D('63'), D('19'), D('0.4')),
    'tortilla': (D('3.5'), D('3.71'), D('2.92'), D('0'), D('736'), D('125'), D('146'), D('3.6')),
    'bagel': (D('1.6'), D('8.43'), D('0.36'), D('0'), D('422'), D('107'), D('219'), D('3.6')),
    'hot_dog': (D('1.4'), D('1.7'), D('7.9'), D('64'), D('547'), D('201'), D('18'), D('0.9')),
    'burger_patty': (D('1.5'), D('0'), D('9.3'), D('66'), D('302'), D('197'), D('14'), D('2')),
    'tuna': (D('1.4'), None, D('3.8'), D('20'), D('588'), D('136'), D('13'), D('1.2')),
    'pork_floss': (None, D('25.1'), D('9.2'), D('103'), D('1467'), D('572'), D('90'), D('3.6')),
    'mayonnaise': (D('0'), D('7.4'), D('8.7'), D('91'), D('687'), D('18'), D('14'), D('0.5')),
    'peanut_butter': (D('10.6'), None, D('10.4'), D('0'), D('306'), D('572'), D('22'), D('2.4')),
    'jam': (D('1.7'), D('53.53'), D('0.4'), D('0'), D('34.7'), D('92'), D('18'), D('0.2')),
    'chocolate_spread': (D('2.1'), D('51.7'), D('0.5'), D('0'), D('68'), D('185'), D('15'), D('2.4')),
    'butter': (D('0'), D('0.1'), D('49.3'), D('115'), D('588.5'), D('13.5'), D('11.5'), D('0.1')),
    'condensed_milk': (D('0'), D('52.4'), D('3.9'), D('22'), D('88'), D('371'), D('267'), D('0.1')),
    'milk_spread': (D('0'), D('34.8'), D('20'), D('48'), D('177'), D('331'), D('200'), D('0.4')),
    'youtiao': (D('1.6'), D('0.5'), D('7.1'), D('0'), D('341'), D('96'), D('9'), D('0.9')),
    'croquette': (D('1.1'), None, D('1.5'), D('7'), D('338'), D('79'), D('7'), D('0.6')),
    'onion_rings': (D('2.8'), D('4'), D('2.4'), D('0'), D('503'), D('173'), D('130'), D('0.3')),
    'sweet_bread': (D('1'), D('13.85'), D('8.95'), D('48'), D('209.5'), D('151'), D('63.5'), D('0.7')),
    'cake': (D('1.6'), D('17.4'), D('9.37'), D('147.7'), D('145.7'), D('152'), D('49.7'), D('1.4')),
    'cookies': (D('2.05'), D('13.25'), D('13.3'), D('7.5'), D('345.5'), D('126.5'), D('22.5'), D('1.3')),
    'potato_chips': (D('2.2'), D('1.9'), D('12.8'), D('0'), D('383'), D('817'), D('17'), D('1.7')),
    'chocolate': (None, D('51.9'), D('21.5'), D('9'), D('101'), D('757'), D('250'), D('3.3')),
    'ice_cream': (D('0'), D('16.1'), D('7.9'), D('10'), D('102'), D('233'), D('66'), D('0.1')),
    'rice_ball': (D('1.1'), None, D('3.9'), D('0'), D('393'), D('86'), D('15'), D('0.6')),
    'onigiri': (D('1.9'), D('1.9'), D('0.8'), D('6'), D('224'), D('74'), D('12'), D('0.3')),
    'sticky_rice': (D('1.1'), None, D('3.1'), D('17'), D('299'), D('79'), D('16'), D('1.6')),
    # Meat, seafood, eggs and blood products
    'chicken_breast': (D('0'), D('0'), D('0.8'), D('93.3'), D('44'), D('444'), D('5.3'), D('0.5')),
    'duck': (D('0'), None, D('10.27'), D('101.3'), D('64'), D('324'), D('8'), D('3.1')),
    'char_siu': (None, D('14.9'), D('5'), D('65'), D('841'), D('243'), D('17'), D('0.7')),
    'beef_slices': (D('0'), D('0'), D('11.87'), D('89.3'), D('64'), D('364'), D('6.7'), D('2.4')),
    'beef_tendon': (D('0'), D('0'), D('0.8'), D('49'), D('524'), D('39'), D('11'), D('0.1')),
    'pork_liver': (D('0'), D('0'), D('3.2'), D('384'), D('112'), D('396'), D('5.3'), D('13.6')),
    'mackerel': (D('0'), D('0'), D('8.4'), D('77'), D('58'), D('333'), D('5'), D('1.7')),
    'clam': (D('0'), D('0'), D('0.25'), D('48.8'), D('557.5'), D('130'), D('132.5'), D('10.3')),
    'fish_ball': (D('0.8'), D('4.9'), D('2.5'), D('30'), D('700'), D('80'), D('490'), D('0.7')),
    'duck_blood': (D('0'), D('0'), D('0.1'), D('41'), D('131'), D('9'), D('5'), D('15.6')),
    'pig_blood_cake': (D('0.9'), D('0'), D('0.3'), D('24'), D('414'), D('83'), D('9'), D('12.8')),
    'century_egg': (D('0'), D('0'), D('2.7'), D('400'), D('599'), D('134'), D('45'), D('1.6')),
    'wonton': (D('0.6'), D('0.8'), D('2.8'), D('21'), D('381'), D('87'), D('7'), D('1.4')),
    # Tofu, beans and nuts
    'fried_tofu_skin': (D('2.3'), None, D('5.1'), D('0'), D('1'), D('137'), D('292'), D('2.5')),
    'fried_tofu': (D('0.7'), D('0'), D('2.3'), D('0'), D('1'), D('196'), D('216'), D('2.5')),
    'baiye_tofu': (D('0.5'), D('0.1'), D('2.1'), D('0'), D('425'), D('17'), D('33'), D('2.1')),
    'edamame': (D('6.4'), D('0.4'), D('0.9'), D('0'), D('1'), D('654'), D('44'), D('3.7')),
    'peanuts': (D('6.6'), D('4.5'), D('10.1'), D('0'), D('2'), D('660'), D('50'), D('2.2')),
    'red_beans': (D('7.2'), D('0.16'), D('0.08'), D('0'), D('0.4'), D('468'), D('33.8'), D('2.8')),
    'mung_beans': (D('4.78'), D('0.39'), D('0.12'), D('0'), D('0.3'), D('286.9'), D('32.7'), D('1.5')),
    'job_tears': (D('1.82'), D('0.28'), D('0.42'), D('0'), D('0'), D('138.4'), D('2.8'), D('1.3')),
    # Vegetables
    'cucumber': (D('0.7'), D('1.3'), D('0.1'), D('0'), D('1'), D('219'), D('18'), D('0.2')),
    'daikon': (D('1.1'), D('2.4'), D('0'), D('0'), D('46'), D('125'), D('24'), D('0.1')),
    'bell_pepper': (D('3'), D('2.2'), D('0.2'), D('0'), D('2'), D('196'), D('12'), D('0.4')),
    'wood_ear': (D('7.4'), D('0.2'), D('0'), D('0'), D('12'), D('56'), D('27'), D('0.8')),
    'taro': (D('1.7'), D('1.6'), D('0'), D('0'), D('0'), D('326'), D('20'), D('0.5')),
    'kimchi': (D('2.8'), D('0.7'), D('0.1'), D('24'), D('487'), D('244'), D('63'), D('1.1')),
    'green_beans': (D('2'), D('1.8'), D('0.1'), D('0'), D('4'), D('193'), D('40'), D('0.6')),
    'bamboo_shoot': (D('1.7'), D('2.2'), D('0.2'), D('0'), D('0'), D('303'), D('10'), D('0.8')),
    # Staples and noodles
    'pasta': (D('1.8'), D('0.56'), D('0.18'), D('0'), D('1'), D('44'), D('7'), D('1.3')),
    'udon': (D('1.5'), D('0.4'), D('0.1'), D('0'), D('192'), D('12'), D('7'), D('0')),
    'glass_noodles': (D('0.4'), None, D('0'), D('0'), D('2.9'), D('3.7'), D('0.6'), D('0.5')),
    'flat_rice_noodles': (D('1.4'), D('0.2'), D('0.2'), D('0'), D('82'), D('3'), D('11'), D('0.3')),
    'rice_cake': (D('0.6'), D('0.1'), D('0.2'), D('0'), D('62'), D('22'), D('4'), D('0.5')),
    'sweet_bun': (D('2.05'), D('12.4'), D('0.95'), D('0'), D('53'), D('116.5'), D('18.5'), D('0.6')),
    'congee': (D('0.2'), D('0'), D('0.8'), D('54'), D('271'), D('53'), D('5'), D('1.7')),
    # Sauces
    'coconut_milk': (D('0.3'), D('1.8'), D('21.4'), D('0'), D('23'), D('183'), D('4'), D('0.9')),
    'tomato_sauce': (D('1.6'), D('6.6'), D('0.4'), D('0'), D('768'), D('217'), D('20'), D('0.6')),
    'cream_sauce': (D('1.4'), D('3.9'), D('1.1'), D('3'), D('934'), D('48'), D('27'), D('0.3')),
    'pesto': (D('2.3'), D('4.6'), D('1.2'), D('0'), D('1211'), D('67'), D('39'), D('1.1')),
    'black_pepper_sauce': (D('1.5'), D('8.9'), D('0.2'), D('0'), D('1762'), D('115'), D('41'), D('0.5')),
    'mushroom_sauce': (D('1.3'), None, D('1'), None, D('355'), D('90'), D('6'), D('0.5')),
    'sesame_paste': (D('10.1'), D('0.9'), D('8.4'), D('0'), D('18'), D('493'), D('318'), D('7.4')),
    # Drinks
    'rice_milk': (D('0.7'), D('10'), D('0.1'), D('0'), D('2'), D('13'), D('4'), D('0.1')),
    'winter_melon_tea': (D('0'), D('8.3'), D('0'), D('0'), D('16'), D('2'), D('3'), D('0.2')),
    'sugarcane_juice': (D('0.1'), D('18'), D('0.1'), D('0'), D('0'), D('22'), D('23'), D('0.6')),
    'apple_juice': (D('0.1'), D('11.1'), D('0.1'), D('0'), D('1'), D('96'), D('2'), D('0')),
    'yakult': (D('0'), D('14.8'), D('0'), D('1'), D('21'), D('59'), D('34'), D('0.1')),
    'cocoa_milk': (D('1.2'), D('9'), D('1.9'), D('8'), D('38'), D('162'), D('105'), D('1.5')),
    'oat_milk': (D('1.1'), D('3.8'), D('0.2'), D('0'), D('14'), D('31'), D('4'), D('0.1')),
    'sports_drink': (D('0'), D('7'), D('0'), D('0'), D('41'), D('18'), D('2'), D('0')),
    'diet_soda': (D('0'), D('0'), D('0'), D('0'), D('10'), D('0'), D('1'), D('0.1')),
    'water': (D('0'), D('0'), D('0'), D('0'), D('0'), D('0'), D('0'), D('0')),
    # Desserts and toppings (sugar syrup comes from the method sweet_soup)
    'jelly_topping': (D('0.1'), D('2.6'), D('0.1'), D('0'), D('56'), D('31'), D('12'), D('0.7')),
    'pudding': (D('0'), D('17'), D('2.4'), D('10'), D('66'), D('117'), D('57'), D('0.1')),
    'douhua': (D('0.6'), D('0.5'), D('0.3'), D('0'), D('22'), D('123'), D('300'), D('0.7')),
    'taro_balls': (D('0.8'), D('2.8'), D('0.1'), D('0'), D('2'), D('183'), D('29'), D('3')),
    'cream': (D('0'), D('3.2'), D('27.1'), D('127'), D('24'), D('98'), D('71'), D('0.4')),
    # ---- meats (2026-11-26, docs/nutrition_model_v0.md section 9) ----
    'chicken_thigh': (D('0'), D('0'), D('3.2'), D('154.7'), D('90.7'), D('397.3'), D('8'), D('1.1')),
    'chicken_wing': (D('0'), D('0'), D('5.47'), D('136'), D('100'), D('237.3'), D('10.7'), D('0.7')),
    'chicken_skin': (D('0'), D('0'), D('14.93'), D('181.3'), D('53.3'), D('194.7'), D('5.3'), D('0.8')),
    'chicken_gizzard': (D('0'), D('0'), D('0.8'), D('272'), D('76'), D('249.3'), D('9.3'), D('2.9')),
    'chicken_heart': (D('0'), D('0'), D('5.87'), D('200'), D('116'), D('282.7'), D('5.3'), D('5.9')),
    'chicken_liver': (D('0'), None, D('2'), D('457.3'), D('124'), D('370.7'), D('5.3'), D('4')),
    'chicken_feet': (D('0'), D('0'), D('2.9'), D('121'), D('102'), D('64'), D('24'), D('0.8')),
    'turkey': (D('0'), D('0'), D('2.8'), D('72'), D('68'), D('482.7'), D('4'), D('1.3')),
    'pork_shoulder': (D('0'), D('0'), D('13.07'), D('94.7'), D('70.7'), D('384'), D('4'), D('1.2')),
    'pork_jowl': (D('0'), D('0.27'), D('11.2'), D('88'), D('57.3'), D('286.7'), D('4'), D('0.7')),
    'pork_lean': (D('0'), D('0.13'), D('1.6'), D('76'), D('54.7'), D('541.3'), D('4'), D('1.5')),
    'pork_tenderloin': (D('0'), D('0'), D('2.93'), D('90.7'), D('61.3'), D('514.7'), D('5.3'), D('1.9')),
    'pork_ribs': (D('0'), D('0'), D('12.8'), D('104'), D('98.7'), D('338.7'), D('44'), D('1.3')),
    'pork_knuckle': (D('0'), D('0'), D('6.9'), D('53'), D('187'), D('190'), D('40'), D('1.3')),
    'pork_intestine': (D('0'), None, D('13.2'), D('166.7'), D('60'), D('22.7'), D('20'), D('2.3')),
    'pork_stomach': (D('0'), None, D('3.7'), D('227'), D('30'), D('28'), D('17'), D('1.8')),
    'pig_blood': (D('0'), D('0'), D('0.1'), D('50'), D('179'), D('30'), D('7'), D('28')),
    'pork_kidney': (D('0'), None, D('0.8'), D('453.3'), D('136'), D('284'), D('9.3'), D('9.6')),
    'pork_heart': (D('0'), None, D('4'), D('86.7'), D('98.7'), D('265.3'), D('4'), D('5.5')),
    'pork_ear': (D('0'), D('0'), D('5.73'), D('129.3'), D('233.3'), D('56'), D('21.3'), D('1.7')),
    'pork_tongue': (D('0'), D('0'), D('5.73'), D('148'), D('158.7'), D('281.3'), D('6.7'), D('4')),
    'beef_brisket': (D('0'), None, D('11.79'), D('92.1'), D('73.6'), D('482.9'), D('7.1'), D('3.2')),
    'beef_steak': (D('0'), D('0.05'), D('7.38'), D('89'), D('67.6'), D('546.2'), D('8.6'), D('3.9')),
    'beef_short_rib': (D('0'), D('0'), D('15.43'), D('100'), D('84.3'), D('457.1'), D('11.4'), D('3.6')),
    'beef_tripe': (D('0'), D('0'), D('0.53'), D('137.3'), D('109.3'), D('2.7'), D('58.7'), D('0.8')),
    'lamb': (D('0'), D('0'), D('7.87'), D('68.7'), D('114.7'), D('404.7'), D('6'), D('2.4')),
    'goose': (D('0'), None, D('4.67'), D('94.7'), D('72'), D('312'), D('14.7'), D('2.5')),
    'duck_wing': (D('0'), D('0'), D('3.2'), D('176'), D('89.3'), D('188'), D('18.7'), D('2.4')),
    'duck_gizzard': (D('0'), D('0'), D('0.53'), D('249.3'), D('105.3'), D('432'), D('4'), D('6.9')),
    'duck_intestine': (D('0'), D('0'), D('2'), D('380'), D('70.7'), D('4'), D('36'), D('2')),
    'jerky': (None, D('23.7'), D('2.43'), D('110.7'), D('1273'), D('683'), D('9.3'), D('2.6')),
    'chinese_bacon': (D('0'), D('0'), D('18.8'), D('76'), D('1539'), D('221'), D('5'), D('0.9')),
    'luncheon_meat': (D('0'), D('0'), D('9.99'), D('71'), D('1411'), D('409'), D('0'), D('0.6')),
    # ---- seafood (2026-11-26, docs/nutrition_model_v0.md section 10) ----
    'tilapia': (D('0'), None, D('1.1'), D('59'), D('34'), D('271'), D('10'), D('0.2')),
    'cod': (D('0'), D('0'), D('6.06'), D('75.6'), D('99.4'), D('334.4'), D('13.8'), D('0.3')),
    'saury': (D('0'), D('0.13'), D('7'), D('53.8'), D('68.8'), D('295'), D('13.8'), D('1.1')),
    'hairtail': (D('0'), D('0'), D('1.13'), D('86.3'), D('67.5'), D('363.8'), D('6.3'), D('0.3')),
    'swordfish': (D('0'), None, D('0'), D('45'), D('45'), D('416.3'), D('10'), D('1.4')),
    'sea_bass': (D('0'), D('0'), D('1.38'), D('83.8'), D('68.8'), D('495'), D('3.8'), D('0.4')),
    'pomfret': (D('0'), D('0'), D('3.5'), D('82.5'), D('393.8'), D('228.8'), D('10'), D('0.4')),
    'milkfish_belly': (D('0'), D('0.88'), D('11.25'), D('133.8'), D('58.8'), D('351.3'), D('7.5'), D('1.4')),
    'spanish_mackerel': (D('0'), None, D('6.38'), D('100'), D('67.5'), D('398.8'), D('5'), D('0.4')),
    'salmon_sashimi': (D('0'), D('0'), D('4.1'), D('57'), D('36'), D('393'), D('6'), D('0')),
    'tuna_sashimi': (D('0'), D('0'), D('0'), D('32'), D('27'), D('511'), D('4'), D('0.9')),
    'eel': (None, D('2.3'), D('5.8'), D('201'), D('421'), D('242'), D('233'), D('1.1')),
    'whitebait': (D('0'), None, D('0.3'), D('291'), D('1841'), D('291'), D('358'), D('0.5')),
    'dried_small_fish': (D('0'), D('0'), D('2.1'), D('669'), D('1753'), D('738'), D('2213'), D('6.8')),
    'shishamo': (D('0'), D('0.13'), D('2.38'), D('248.8'), D('387.5'), D('221.3'), D('396.3'), D('1.8')),
    'oyster': (D('0'), D('0.5'), D('0.63'), D('58.8'), D('242.5'), D('168.8'), D('25'), D('6.8')),
    'oyster_omelette': (D('0.5'), D('0.3'), D('4.8'), D('100'), D('479'), D('91'), D('31'), D('2.9')),
    'crab': (D('0'), None, D('2.25'), D('370'), D('386.3'), D('318.8'), D('98.8'), D('3.3')),
    'crab_stick': (None, D('3.1'), D('0.2'), None, D('694'), D('69'), D('90'), D('0.5')),
    'scallop': (D('0'), D('0'), D('0.13'), D('47.5'), D('1186.3'), D('63.8'), D('7.5'), D('0.4')),
    'mussel': (D('0'), None, D('0.88'), D('87.5'), D('376.3'), D('178.8'), D('50'), D('5.3')),
    'octopus': (D('0'), None, None, D('228.8'), D('287.5'), D('68.8'), D('17.5'), D('7.6')),
    'small_squid': (D('0'), None, D('0.25'), D('395'), D('311.3'), D('193.8'), D('13.8'), D('0.9')),
    'squid_ball': (D('1.9'), D('2.6'), D('2.7'), D('113'), D('456'), D('131'), D('11'), D('0.2')),
    'shrimp_ball': (None, None, D('0.9'), D('35'), D('780'), D('47'), D('406'), D('1.2')),
    'kamaboko': (D('1.3'), D('2.9'), D('0.4'), D('17'), D('863'), D('29'), D('45'), D('0')),
    'dried_shrimp': (D('0'), D('0'), D('0.8'), D('645'), D('3186'), D('708'), D('1075'), D('4.9')),
    # ---- vegetables (2026-12-23, docs/nutrition_model_v0.md section 11) ----
    'cauliflower': (D('2'), D('2.5'), D('0'), D('0'), D('14'), D('266'), D('21'), D('0.6')),
    'baby_broccoli': (D('3'), D('0.9'), D('0.3'), D('0'), D('6'), D('314'), D('41'), D('0.6')),
    'asparagus': (D('1.2'), D('1.7'), D('0.1'), D('0'), D('4'), D('264'), D('14'), D('1.1')),
    'water_bamboo': (D('2.1'), D('1.8'), D('0.1'), D('0'), D('5'), D('219'), D('3'), D('0.4')),
    'baby_corn': (D('2.1'), D('3'), D('0.1'), D('0'), D('0'), D('219'), D('9'), D('0.3')),
    'celery': (D('1.4'), D('1.3'), D('0'), D('0'), D('65'), D('314'), D('83'), D('0.6')),
    'burdock': (D('5.1'), D('1.3'), D('0.2'), D('0'), D('15'), D('358'), D('46'), D('0.8')),
    'lotus_root': (D('3.3'), D('3.2'), D('0.1'), D('0'), D('16'), D('327'), D('24'), D('0.5')),
    'chinese_yam': (D('1.3'), D('0.3'), D('0.1'), D('0'), D('4'), D('533'), D('17'), D('0.8')),
    'kohlrabi': (D('0.9'), D('2.8'), D('0.1'), D('0'), D('18'), D('260'), D('23'), D('0.2')),
    'water_chestnut': (D('1.4'), D('3.9'), D('0.1'), D('0'), D('3'), D('453'), D('4'), D('0.5')),
    'beetroot': (D('2'), D('5.9'), D('0'), D('0'), D('141'), D('284'), D('8'), D('0')),
    'cabbage': (D('1.1'), D('2.7'), D('0'), D('0'), D('11'), D('187'), D('47'), D('0.4')),
    'red_cabbage': (D('2.1'), D('2.4'), D('0'), D('0'), D('13'), D('250'), D('51'), D('0.4')),
    'napa_cabbage': (D('0.9'), D('1.9'), D('0.1'), D('0'), D('24'), D('167'), D('40'), D('0.4')),
    'small_pak_choi': (D('1.4'), D('0.4'), D('0.1'), D('0'), D('51'), D('256'), D('122'), D('1.5')),
    'bok_choy': (D('1.2'), D('0.4'), D('0.1'), D('0'), D('53'), D('246'), D('93'), D('1.4')),
    'water_spinach': (D('2.9'), D('0'), D('0.1'), D('0'), D('113'), D('288'), D('70'), D('1.9')),
    'spinach': (D('1.9'), D('0'), D('0.1'), D('0'), D('43'), D('510'), D('81'), D('2.9')),
    'sweet_potato_leaves': (D('3.3'), D('0'), D('0.1'), D('0'), D('39'), D('401'), D('105'), D('2.5')),
    'yu_choy': (D('1.5'), D('0.2'), D('0.1'), D('0'), D('24'), D('444'), D('112'), D('1.3')),
    'leaf_lettuce': (D('1.6'), D('0.6'), D('0.1'), D('0'), D('8'), D('283'), D('52'), D('0.8')),
    'iceberg_lettuce': (D('0.9'), D('1.5'), D('0'), D('0'), D('7'), D('145'), D('18'), D('0.4')),
    'gai_lan': (D('1.9'), D('0'), D('0.1'), D('0'), D('27'), D('292'), D('181'), D('1.4')),
    'amaranth': (D('2.75'), D('0.2'), D('0.1'), D('0'), D('16'), D('474'), D('148'), D('6.6')),
    'garland_chrysanthemum': (D('1.6'), D('0'), D('0.1'), D('0'), D('69'), D('362'), D('46'), D('1.5')),
    'mustard_greens': (D('1.6'), D('0.8'), D('0'), D('0'), D('9'), D('330'), D('80'), D('1.2')),
    'chayote_shoots': (D('2.3'), None, D('0'), D('0'), D('3'), D('220'), D('43'), D('1.4')),
    'water_snowflake': (D('1.9'), D('0.6'), D('0.1'), D('0'), D('111'), D('229'), D('26'), D('3.7')),
    'garlic_chives': (D('2.4'), D('1.1'), D('0.1'), D('0'), D('2'), D('312'), D('56'), D('1.4')),
    'gynura': (D('2.6'), None, None, D('0'), D('13'), D('312'), D('122'), D('6')),
    'pea_shoots': (D('2.3'), D('0'), D('0.1'), D('0'), D('4'), D('363'), D('36'), D('1.8')),
    'luffa': (D('1'), D('2.1'), D('0.1'), D('0'), D('0'), D('117'), D('10'), D('0.2')),
    'winter_melon': (D('1.1'), D('1.4'), D('0'), D('0'), D('2'), D('165'), D('11'), D('0.3')),
    'bitter_melon': (D('2.8'), D('0.5'), D('0.1'), D('0'), D('3'), D('207'), D('20'), D('0.3')),
    'zucchini': (D('0.9'), None, D('0'), D('0'), D('0'), D('391'), D('22'), D('0.7')),
    'large_cucumber': (D('0.5'), D('2.3'), D('0'), D('0'), D('3'), D('116'), D('15'), D('1.3')),
    'chayote': (D('1.5'), D('2.9'), D('0.2'), D('0'), D('0'), D('184'), D('26'), D('0')),
    'bottle_gourd': (D('1.3'), D('2'), D('0.1'), D('0'), D('1'), D('103'), D('17'), D('0.1')),
    'snow_peas': (D('3.2'), D('3.2'), D('0.1'), D('0'), D('4'), D('154'), D('49'), D('1')),
    'sugar_snap_peas': (D('2.7'), D('3.8'), D('0.1'), D('0'), D('2'), D('173'), D('46'), D('2.1')),
    'green_peas': (D('8'), D('3.8'), D('0.2'), D('0'), D('21'), D('225'), D('35'), D('1.7')),
    'long_beans': (D('2.3'), D('2'), D('0.1'), D('0'), D('2'), D('171'), D('35'), D('0.7')),
    'lima_beans': (D('5.1'), D('0.6'), D('0.2'), D('0'), D('3'), D('642'), D('17'), D('5.9')),
    'soybean_sprouts': (D('3.3'), D('0.4'), D('0.3'), D('0'), D('7'), D('274'), D('19'), D('1.1')),
    'okra': (D('3.7'), D('2.6'), D('0.1'), D('0'), D('9'), D('203'), D('94'), D('0.7')),
    'shiitake': (D('3.8'), D('0.5'), D('0'), D('0'), D('1'), D('277'), D('3'), D('0.6')),
    'enoki': (D('2.3'), D('2.9'), D('0.1'), D('0'), D('2'), D('385'), D('1'), D('0.9')),
    'king_oyster_mushroom': (D('3.1'), D('2.9'), D('0.1'), D('0'), D('3'), D('272'), D('1'), D('0.3')),
    'shimeji': (D('2.2'), D('1.7'), D('0'), D('0'), D('2'), D('339'), D('2'), D('0.5')),
    'oyster_mushroom': (D('1.3'), D('1.4'), D('0'), D('0'), D('1'), D('248'), D('1'), D('0.6')),
    'button_mushroom': (D('1.3'), D('0.3'), D('0.1'), D('0'), D('19'), D('334'), D('4'), D('0.9')),
    'white_fungus': (D('6.4'), D('0'), D('0'), D('0'), D('5'), D('362'), D('5'), D('0')),
    'wakame': (D('0.5'), D('0.65'), D('0.13'), D('0'), D('872'), D('50'), D('150'), D('2.2')),
    'nori': (D('29'), D('0'), D('0.5'), D('0'), D('968'), D('2754'), D('342'), D('56.2')),
    # ---- TFND 2025 UPDATE1 expansion (2026-12-25, docs/nutrition_model_v0.md section 12) ----
    'mountain_fern': (D('3.3'), D('0'), D('0.1'), D('0'), D('5.4'), D('350.4'), D('47.3'), D('0.2')),
    'vegetable_fern': (D('2.9'), None, None, D('0'), D('6.2'), D('347.4'), D('16.9'), D('1.4')),
    'malabar_spinach': (D('2.1'), None, None, D('0'), D('20'), D('300'), D('68'), D('1.1')),
    'madeira_vine': (D('1.2'), D('0'), D('0.2'), D('0'), D('25.1'), D('452.4'), D('92.4'), D('2.3')),
    'scallion': (D('2.2'), D('3.1'), D('0.1'), D('0'), D('1'), D('194.3'), D('38.5'), D('0.6')),
    'alfalfa_sprouts': (D('1.8'), D('0.3'), D('0'), D('0'), D('64.8'), D('249.1'), D('40.8'), D('0.7')),
    'red_bell_pepper': (D('1.9'), D('4.9'), D('0.2'), D('0'), D('1.4'), D('290.3'), D('8.5'), D('0.5')),
    'yellow_bell_pepper': (D('1.9'), None, None, D('0'), D('0.6'), D('192.2'), D('7.1'), D('0.2')),
    'thai_basil': (D('3.4'), D('0.1'), D('0.1'), D('0'), D('1.6'), D('347.1'), D('190.8'), D('4.7')),
    'cilantro': (D('3.2'), None, None, D('0'), D('16.9'), D('302.9'), D('60.7'), D('2.4')),
    'garlic': (D('4.2'), D('1'), D('0.2'), D('0'), D('4.3'), D('423.2'), D('11.1'), D('1.1')),
    'jicama': (D('1.3'), D('4'), D('0'), D('0'), D('4.1'), D('107.9'), D('12.2'), D('0.1')),
    'water_caltrop': (D('2.2'), D('1.3'), D('0.1'), D('0'), D('14.7'), D('396.3'), D('22.6'), D('1.1')),
    'straw_mushroom': (D('1.8'), D('0.4'), D('0'), D('0'), D('2.7'), D('418.7'), D('4.2'), D('1.3')),
    'maitake': (D('0.3'), D('0.5'), D('0'), D('0'), D('0.5'), D('229.3'), D('0.4'), D('0.2')),
    'abalone_mushroom': (D('0.7'), None, D('0'), D('0'), D('2'), D('340.7'), D('0.9'), D('0.7')),
    'golden_oyster_mushroom': (D('1.7'), D('0.6'), D('0.1'), D('0'), D('0.1'), D('328.4'), D('2.9'), D('1.4')),
    'lions_mane_mushroom': (D('2.3'), D('0.4'), D('0.1'), D('0'), D('2.2'), D('314.4'), D('1.9'), D('0.4')),
    'wax_apple': (D('0.8'), D('7.8'), D('0.1'), D('0'), D('1.9'), D('91.4'), D('2.6'), D('0.1')),
    'sugar_apple': (D('2.7'), D('16'), D('0.1'), D('0'), D('7'), D('390'), D('18'), D('0.3')),
    'passion_fruit': (D('4.9'), D('11.5'), D('0.3'), D('0'), D('2.1'), D('272.7'), D('8.4'), D('0.7')),
    'melon': (D('0.6'), D('6'), D('0.1'), D('0'), D('13.1'), D('225.2'), D('8.8'), D('0.3')),
    'pear': (D('1'), D('6.9'), D('0'), D('0'), D('0.3'), D('156.9'), D('1.7'), D('0.1')),
    'peach': (D('1.7'), D('6.4'), D('0'), D('0'), D('1.9'), D('205.3'), D('5.4'), D('0.2')),
    'lychee': (D('0.8'), D('14.1'), D('0.1'), D('0'), D('1.2'), D('184.7'), D('4'), D('0.1')),
    'longan': (D('1.8'), D('15.2'), D('0.2'), D('0'), D('2.6'), D('282.2'), D('4.5'), D('0.4')),
    'pomelo': (D('0.9'), D('10'), D('0'), D('0'), D('0.8'), D('161.5'), D('11.3'), D('0.1')),
    'grapefruit': (D('1.1'), D('6.4'), D('0.1'), D('0'), D('0'), D('184.3'), D('16.3'), D('0.2')),
    'avocado': (D('3.4'), D('0.9'), D('1.1'), D('0'), D('2.1'), D('251.5'), D('6.3'), D('0.3')),
    'blueberry': (D('1.8'), D('9.1'), D('0.1'), D('0'), D('0.3'), D('74.6'), D('10.5'), D('0.3')),
    'starfruit': (D('1.3'), D('6.3'), D('0'), D('0'), D('0.3'), D('151.9'), D('1.6'), D('0.2')),
    'jujube': (D('1.6'), D('7.3'), D('0'), D('0'), D('2.2'), D('191.1'), D('7.1'), D('0.3')),
    'persimmon': (D('1.2'), D('13'), D('0'), D('0'), D('2.9'), D('130.9'), D('7.7'), D('0.4')),
    'mulberry': (D('1.3'), D('3.8'), D('0.2'), D('0'), D('0.8'), D('180.3'), D('41.4'), D('0.4')),
    'almonds': (D('9.8'), D('4.3'), D('4.2'), D('0'), D('1'), D('728.1'), D('252.8'), D('3.6')),
    'walnuts': (D('6.2'), D('1.8'), D('6.1'), D('0'), D('4.5'), D('453.2'), D('98.6'), D('2.7')),
    'cashews': (D('3.6'), D('7.2'), D('9.9'), D('0'), D('11.3'), D('646.8'), D('44.6'), D('6.6')),
    'pistachios': (D('13.6'), D('6.2'), D('5.8'), D('0'), D('462.3'), D('987.7'), D('106.5'), D('3.3')),
    'macadamia': (D('6.3'), D('4.8'), D('12.2'), D('0'), D('1.4'), D('443.7'), D('57.8'), D('2')),
    'chia_seeds': (D('29.7'), D('0.4'), D('3.3'), D('0'), D('0.5'), D('880.6'), D('830.9'), D('6.6')),
    'flax_seeds': (D('23.1'), D('1.3'), D('4.3'), D('0'), D('46.4'), D('629.5'), D('253'), D('6.7')),
    'black_sesame': (D('14.7'), D('0.6'), D('8.3'), D('0'), D('0.8'), D('538.6'), D('1250.6'), D('9')),
    'low_fat_milk': (D('0'), D('4.7'), D('0.7'), D('6.7'), D('28.2'), D('146.9'), D('95.9'), D('0')),
    'black_soy_milk': (D('1'), D('0.5'), D('0.3'), D('0'), D('3.9'), D('146.5'), D('8.7'), D('0.6')),
    'potsticker': (D('1.5'), D('1.5'), D('3.6'), D('11.4'), D('314'), D('116'), D('9'), D('0.7')),
    'xiaolongbao': (D('1.2'), None, D('5.6'), D('2.1'), D('248'), D('130'), D('11'), D('0.5')),
    'shaobing': (D('1.2'), None, D('1.5'), D('0'), D('458'), D('81'), D('8'), D('1')),
    'chive_box': (D('1.4'), D('1.2'), D('2.7'), D('36'), D('287'), D('180'), D('59'), D('1.5')),
    'shumai': (D('2.2'), None, D('3.4'), D('23.8'), D('383.7'), D('252.1'), D('19.6'), D('1')),
    'zongzi': (D('0.6'), None, D('3.3'), D('60.7'), D('343'), D('106'), D('8'), D('1.3')),
    'pickled_mustard': (D('2.3'), D('0'), D('0.1'), D('0'), D('1447.2'), D('150.4'), D('50'), D('1.1')),
    'zha_cai': (D('2.9'), D('0'), D('0.1'), D('0'), D('2790'), D('89.7'), D('47.1'), D('2')),
    'peanut_gluten': (D('1.1'), D('8.1'), D('2'), D('0'), D('778'), D('93'), D('11'), D('1.8')),
    'seitan_roll': (D('0.6'), None, D('0.4'), D('0'), D('47.5'), D('32.6'), D('6.2'), D('2')),
    'sesame_tangyuan': (D('0.9'), D('9.7'), D('6.6'), D('0'), D('3'), D('45'), D('61'), D('0.8')),
    'mullet_roe': (D('0'), D('0'), D('5.1'), D('807.8'), D('866.9'), D('278.8'), D('8.7'), D('2.3')),
    'sea_cucumber': (D('0'), D('0'), D('0'), D('0'), D('50.9'), D('1.5'), D('64.8'), D('0.6')),
    'lobster': (D('0'), None, D('0'), D('107.6'), D('292.5'), D('557.5'), D('15'), D('0.4')),
    'sakura_shrimp': (D('0'), D('0'), D('0.4'), D('223.3'), D('503.6'), D('208.9'), D('613.7'), D('0.7')),
    # ---- everyday foods (2026-12-26, docs/nutrition_model_v0.md section 13) ----
    # Eggs, tofu, beans
    'salted_egg': (D('0'), D('0.1'), D('4.6'), D('544'), D('1672'), D('135'), D('73'), D('3')),
    'tea_egg': (D('0'), D('1.8'), D('3.1'), D('390'), D('444'), D('110'), D('50'), D('2.6')),
    'quail_egg': (D('0'), D('0'), D('4.5'), D('547'), D('89'), D('13'), D('58'), D('2.6')),
    'steamed_egg': (D('0'), None, D('1.7'), D('156'), D('151'), D('53'), D('24'), D('0.9')),
    'tamagoyaki': (D('0'), D('6.5'), D('2.59'), D('320'), D('450'), D('130'), D('41'), D('1.3')),
    'soft_tofu': (D('0.8'), D('0.6'), D('0.5'), D('0'), D('32'), D('165'), D('13'), D('1.3')),
    'fresh_tofu_skin': (D('0.6'), D('0'), D('1.7'), D('0'), D('23'), D('382'), D('62'), D('4.7')),
    'frozen_tofu': (D('2.2'), D('0.6'), D('1.3'), D('0'), D('8'), D('109'), D('240'), D('2.5')),
    'vegetarian_meat': (D('5.5'), D('1.5'), D('1.8'), D('0'), D('731'), D('351'), D('120'), D('4.3')),
    'natto': (D('5.4'), D('4.89'), D('1.59'), D('0'), D('7'), D('729'), D('217'), D('8.6')),
    # Rice, noodles, bread, snacks
    'mixed_grain_rice': (D('2.58'), D('0.47'), D('0.42'), D('0'), D('1.1'), D('137.5'), D('10'), D('0.8')),
    'oatmeal': (D('1.97'), D('0.17'), D('0.32'), D('0'), D('0.6'), D('62.2'), D('5.6'), D('0.8')),
    'rolled_oats': (D('10.5'), D('0.9'), D('1.7'), D('0'), D('3'), D('332'), D('30'), D('4.4')),
    'mee_sua': (D('0.92'), D('0.81'), D('0.15'), D('0'), D('65.8'), D('17.3'), D('6.3'), D('0.4')),
    'yi_noodles': (D('2.05'), None, None, D('1.4'), D('132'), D('33.5'), D('4.5'), D('0.5')),
    'fried_yi_noodles': (D('1.2'), None, D('1.64'), D('4.8'), D('396'), D('48.8'), D('2.8'), D('0.4')),
    'soba': (D('2.6'), D('0.2'), D('0.3'), D('0'), D('136'), D('24'), D('11'), D('0.8')),
    'mi_tai_mu': (D('0.1'), None, D('0'), D('0'), D('10'), D('5'), D('10'), D('0.4')),
    'french_bread': (D('2.2'), D('4.62'), D('0.53'), D('0'), D('602'), D('117'), D('52'), D('3.9')),
    'pizza': (D('2'), D('3.7'), D('2.8'), D('13'), D('437'), D('125'), D('157'), D('0.6')),
    'pan_fried_bun': (D('2'), D('2.2'), D('1.6'), D('8'), D('310'), D('129'), D('41'), D('0.6')),
    # Sauces and toppings
    'ketchup': (D('1.4'), None, D('0'), D('0'), D('1116'), D('392'), D('11'), D('0.8')),
    'soy_paste': (D('0.4'), None, D('0'), D('0'), D('4050'), D('327'), D('2'), D('2.6')),
    'sweet_chili_sauce': (D('0.6'), None, D('0'), D('0'), D('1968'), D('123'), D('9'), D('1')),
    'shacha_sauce': (D('3.7'), None, D('13.2'), D('33'), D('421'), D('355'), D('202'), D('4')),
    'chili_sauce': (D('4.7'), None, D('0.5'), D('0'), D('4948'), D('226'), D('37'), D('1.8')),
    'miso_paste': (D('4.5'), D('18'), D('1'), D('0'), D('4153'), D('345'), D('43'), D('1.8')),
    'miso_soup': (D('0.32'), D('1.26'), D('0.07'), D('0'), D('290.7'), D('24.2'), D('3'), D('0.1')),
    'honey': (D('0.2'), D('82.12'), D('0'), D('0'), D('4'), D('52'), D('6'), D('0.4')),
    'shredded_cheese': (D('0'), D('0.4'), D('15.8'), D('76'), D('548'), D('75'), D('940'), D('0.1')),
    'fried_shallots': (D('14.5'), None, D('14.2'), D('0'), D('30'), D('702'), D('95'), D('10.7')),
    'peanut_powder': (D('4.9'), None, D('7.01'), D('0'), D('11'), D('940'), D('115'), D('6.8')),
    'white_sesame': (D('10.1'), D('0.9'), D('8.4'), D('0'), D('18'), D('493'), D('318'), D('7.4')),
    'chili_pepper': (D('11.4'), D('3'), D('0.4'), D('0'), D('6'), D('517'), D('21'), D('1.7')),
    'ginger': (D('2.7'), D('0.7'), D('0.1'), D('0'), D('7'), D('297'), D('17'), D('0.7')),
    'lemon': (D('1.2'), D('0.9'), D('0.2'), D('0'), D('4'), D('150'), D('26'), D('0.2')),
    # Pickles and vegetables
    'taiwanese_kimchi': (D('0.8'), D('11.2'), D('0.1'), D('0'), D('330'), D('132'), D('25'), D('0')),
    'preserved_radish': (D('7.2'), None, None, D('0'), D('3279'), D('400'), D('92'), D('2.1')),
    'snow_cabbage': (D('1.7'), D('0.3'), D('0'), D('0'), None, D('322'), D('88'), D('1.3')),
    'braised_bamboo': (D('1.7'), D('0.2'), D('0.1'), D('0'), D('68'), D('93'), D('22'), D('0.2')),
    'daylily': (D('2.9'), D('3'), D('0.2'), D('0'), D('2'), D('269'), D('23'), D('0.6')),
    'yellow_chives': (D('1.7'), None, D('0'), D('0'), D('3'), D('158'), D('19'), D('0.6')),
    'green_garlic': (D('3.2'), D('3'), D('0.1'), D('0'), D('3'), D('279'), D('64'), D('1.1')),
    # Seafood, offal
    'chikuwa': (D('0'), D('5.5'), D('0.14'), D('21'), D('990'), D('57'), D('48'), D('0.2')),
    'fish_roe': (D('0'), None, D('2.4'), D('643'), D('150'), D('221'), D('41'), D('1.5')),
    'dried_tiny_shrimp': (D('0'), None, D('0.5'), D('426'), D('4273'), D('468'), D('1381'), D('6.3')),
    'pork_skin': (D('0'), D('0'), D('14.5'), D('70'), D('109'), D('38'), D('8'), D('0.3')),
    'pork_small_intestine': (D('0'), D('0.13'), D('11.07'), D('278.7'), D('112'), D('240'), D('9.3'), D('1.9')),
    'beef_tongue': (D('0'), D('0'), D('8.13'), D('132'), D('65'), D('184'), D('5'), D('2.6')),
}
PLANT_NO_CHOLESTEROL = '植物性，膽固醇 0（同類較新樣品如 R4700902 傳統豆腐、E3000104 甘藍記 0）'
ANIMAL_NO_FIBER = '動物性，膳食纖維 0（同類較新樣品如 I0108302 牛腱、K01001 雞蛋平均值記 0）'
LOW_FAT_NO_SAT_FAT = '粗脂肪 ≤ 0.2 g，缺的飽和脂肪以 0 計（飽和脂肪不超過粗脂肪）'
MICRO_NOTES = {
    'cooked_rice': '糖：A05002 稉米平均值 0.1 g × 41.0/77.8（生米到熟飯的碳水比例）；' + PLANT_NO_CHOLESTEROL,
    'noodles': '糖：R2000201 油麵條（乾）1.6 g × 163/361（熱量比例）；' + PLANT_NO_CHOLESTEROL,
    'instant_noodles': 'R2100201 × 0.4（泡開，同熱量）；鈉已含調味包',
    'rice_noodles': '假設：R1100301 細米粉（乾）× 110/355；糖、飽和脂肪沒有資料；' + PLANT_NO_CHOLESTEROL,
    'leafy_vegetable': ('三筆平均；E5600101 蕹菜缺的糖、飽和脂肪用 E5600102（4 月樣品），E3000101 甘藍缺的糖用 '
                        'E30001 甘藍平均值、飽和脂肪用 E3000104；' + PLANT_NO_CHOLESTEROL),
    'gourd_vegetable': PLANT_NO_CHOLESTEROL,
    'pickles': '兩筆平均；R4401601 缺的糖、飽和脂肪用 R4400401 花瓜罐頭；' + PLANT_NO_CHOLESTEROL,
    'egg': '糖：K01001 雞蛋平均值；' + ANIMAL_NO_FIBER,
    'braised_egg': '糖：K0120101 雞滷蛋（市售）；' + ANIMAL_NO_FIBER,
    'tofu': '糖：R4700902 傳統豆腐（2022 年樣品）；' + PLANT_NO_CHOLESTEROL,
    'dried_tofu': '糖：R4700202 五香豆干；' + PLANT_NO_CHOLESTEROL,
    'chicken': '÷ 烹調產率 0.75；' + ANIMAL_NO_FIBER,
    'chicken_cutlet': '÷ 0.75；碳水 0 g，糖以 0 計；' + ANIMAL_NO_FIBER,
    'pork': '÷ 0.75；' + ANIMAL_NO_FIBER,
    'braised_pork_mince': '膳食纖維、糖沒有資料（含醬油、蔥乾）',
    'beef': '÷ 0.70；糖：I0108302 牛後腿腱子心（2022 年樣品）；' + ANIMAL_NO_FIBER,
    'fish': '÷ 0.80；碳水 0.3 g，糖以 0 計；' + ANIMAL_NO_FIBER,
    'thick_soup': '假設：R5900101 肉羹 × 1/4；勾芡湯底的調味沒有資料，鈉不算',
    'clear_broth': '碳水 0.2 g，糖以 0 計；' + ANIMAL_NO_FIBER,
    'meatball_bawan': 'R0700101 各項都有資料',
    'pancake_skin': 'R2700301 各項都有資料',
    'batter_coating': '糖沒有資料；' + PLANT_NO_CHOLESTEROL,
    # Fruit (raw, edible part)
    'banana': PLANT_NO_CHOLESTEROL,
    'guava': PLANT_NO_CHOLESTEROL,
    'apple': PLANT_NO_CHOLESTEROL,
    'orange': PLANT_NO_CHOLESTEROL,
    'watermelon': PLANT_NO_CHOLESTEROL,
    'papaya': LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'pineapple': PLANT_NO_CHOLESTEROL,
    'grapes': PLANT_NO_CHOLESTEROL,
    'mango': PLANT_NO_CHOLESTEROL,
    'kiwi': PLANT_NO_CHOLESTEROL,
    'dragon_fruit': PLANT_NO_CHOLESTEROL,
    'cherry_tomato': PLANT_NO_CHOLESTEROL,
    'tangerine': PLANT_NO_CHOLESTEROL,
    'strawberry': PLANT_NO_CHOLESTEROL,
    # Drinks (added sugar comes from the sweetness method drink_*)
    'tea': '鈉、鉀、鈣、鐵用 O0700901 瓶裝烏龍茶；脂肪、糖、飽和脂肪未分析，碳水 0 g、脂肪極低，以 0 計；' + PLANT_NO_CHOLESTEROL,
    'black_coffee': '膳食纖維用 O0700201 無糖咖啡飲料；' + PLANT_NO_CHOLESTEROL,
    'milk': 'L01021 各項都有資料',
    'milk_tea': '茶湯 92%（礦物質用 O0700901）＋ 奶精粉 8%；加的糖另依甜度算（烹調方式）；' + PLANT_NO_CHOLESTEROL,
    'fresh_milk_tea': '膳食纖維未分析，組成的紅茶茶湯、鮮乳都記 0，以 0 計',
    'soy_milk': PLANT_NO_CHOLESTEROL,
    'tapioca_pearls': '假設：R4100201 粉圓（未烹調）÷ 2.5；泡珍珠的糖漿算在飲料甜度',
    'orange_juice': 'O0100401 各項都有資料',
    'cola': '糖未分析：碳酸水加糖，碳水 12.8 g 都算糖；蛋白質、脂肪未分析，以 0 計',
    'yogurt': '乳製品，膳食纖維 0',
    'ice': '冰塊（水）沒有熱量和營養素',
    # Bread and breakfast
    'toast': 'Q1000101 各項都有資料',
    'burger_bun': 'Q1001001 各項都有資料',
    'croissant': 'Q0700101 各項都有資料',
    'ham': '膳食纖維沒有資料（加工肉品含澱粉）',
    'bacon': '碳水 0 g；' + ANIMAL_NO_FIBER,
    'cheese_slice': '乳製品，膳食纖維 0',
    'chicken_nuggets': '膳食纖維沒有資料（含裹粉）',
    'french_fries': 'R4100401 各項都有資料',
    'radish_cake': 'Q0100401 各項都有資料',
    # Meat, seafood, sauces
    'pork_loin': '÷ 0.75；' + ANIMAL_NO_FIBER,
    'pork_belly': '÷ 0.75；' + ANIMAL_NO_FIBER,
    'salmon': '÷ 0.80；' + ANIMAL_NO_FIBER,
    'milkfish': '÷ 0.80；碳水 0.2 g，糖以 0 計；' + ANIMAL_NO_FIBER,
    'shrimp': '÷ 0.80；J21009 各項都有資料',
    'squid': '÷ 0.80；' + ANIMAL_NO_FIBER,
    'fish_cake': 'R6700401 各項都有資料',
    'pork_meatball': '碳水 0 g；' + ANIMAL_NO_FIBER,
    'sausage': '膳食纖維沒有資料（加工肉品）',
    'curry_sauce': '咖哩塊 × 230/(230+1250)',
    'gravy_sauce': '水為基底之勾芡醬汁／丼汁估算（含醬油鈉與少量糖、澱粉）',
    # Vegetables (raw values; cooking oil and salt come from the method)
    'carrot': PLANT_NO_CHOLESTEROL,
    'broccoli': 'E5800402 各項都有資料',
    'bean_sprouts': LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'mushroom': '三筆平均；' + PLANT_NO_CHOLESTEROL,
    'eggplant': PLANT_NO_CHOLESTEROL,
    'corn': PLANT_NO_CHOLESTEROL,
    'potato': 'B0700202 各項都有資料',
    'sweet_potato': PLANT_NO_CHOLESTEROL,
    'pumpkin': PLANT_NO_CHOLESTEROL,
    'onion': PLANT_NO_CHOLESTEROL,
    'tomato': PLANT_NO_CHOLESTEROL,
    'kelp': PLANT_NO_CHOLESTEROL,
    # Staples
    'brown_rice': '× 41.0/77.8（生米到熟飯）；紫米（黑糯糙米）熱量相近；' + PLANT_NO_CHOLESTEROL,
    'dumplings': 'R2200801 各項都有資料',
    'steamed_bun': '飽和脂肪用 R2400101 冷凍白饅頭；糖沒有資料；以麵粉為主，膽固醇以 0 計',
    'meat_bun': 'R2300901 各項都有資料',
    # Bread, breakfast, spreads and snacks (2026-11-26, second batch)
    'scallion_pancake': 'R2700101 各項都有資料',
    'tortilla': 'USDA 18364 各項都有資料',
    'bagel': 'USDA 18001 各項都有資料',
    'hot_dog': 'R5300601 各項都有資料',
    'burger_patty': 'R5500101 各項都有資料',
    'tuna': '糖沒有資料',
    'pork_floss': '膳食纖維沒有資料',
    'mayonnaise': 'P1100102 各項都有資料',
    'peanut_butter': '糖沒有資料；' + PLANT_NO_CHOLESTEROL,
    'jam': '三筆平均；草莓果醬缺的糖用 P1300501 柚子果醬；' + PLANT_NO_CHOLESTEROL,
    'chocolate_spread': PLANT_NO_CHOLESTEROL,
    'butter': '油脂，膳食纖維 0' + '；兩筆平均',
    'condensed_milk': '乳製品，膳食纖維 0',
    'milk_spread': '奶油、糖、奶粉，膳食纖維 0',
    'youtiao': 'R3000101 各項都有資料',
    'croquette': '糖沒有資料',
    'onion_rings': 'R4400501 各項都有資料',
    'sweet_bread': '兩筆平均，各項都有資料',
    'cake': '三筆平均，各項都有資料',
    'cookies': '兩筆平均，各項都有資料',
    'potato_chips': 'Q4200201 各項都有資料',
    'chocolate': '膳食纖維沒有資料',
    'ice_cream': '乳製品，膳食纖維以 0 計',
    'rice_ball': '糖沒有資料',
    'onigiri': 'R0300101 各項都有資料',
    'sticky_rice': '糖沒有資料',
    # Meat, seafood, eggs and blood products
    'chicken_breast': '÷ 0.75；' + ANIMAL_NO_FIBER,
    'duck': '÷ 0.75；糖沒有資料；' + ANIMAL_NO_FIBER,
    'char_siu': '膳食纖維沒有資料（含糖醃料）',
    'beef_slices': '÷ 0.75；' + ANIMAL_NO_FIBER,
    'beef_tendon': ANIMAL_NO_FIBER,
    'pork_liver': '÷ 0.75；' + ANIMAL_NO_FIBER,
    'mackerel': '碳水 0 g，糖以 0 計；' + ANIMAL_NO_FIBER,
    'clam': '÷ 0.80；' + ANIMAL_NO_FIBER,
    'fish_ball': 'R6100401 各項都有資料',
    'duck_blood': ANIMAL_NO_FIBER,
    'pig_blood_cake': 'R0600101 各項都有資料',
    'century_egg': ANIMAL_NO_FIBER,
    'wonton': 'R2201301 各項都有資料',
    # Tofu, beans and nuts
    'fried_tofu_skin': '糖沒有資料；' + PLANT_NO_CHOLESTEROL,
    'fried_tofu': PLANT_NO_CHOLESTEROL,
    'baiye_tofu': PLANT_NO_CHOLESTEROL,
    'edamame': PLANT_NO_CHOLESTEROL,
    'peanuts': PLANT_NO_CHOLESTEROL,
    'red_beans': '× 128/329（USDA 煮熟／乾）；' + PLANT_NO_CHOLESTEROL,
    'mung_beans': '× 105/347（USDA 煮熟／乾）；' + PLANT_NO_CHOLESTEROL,
    'job_tears': '× 123/352（USDA 大麥仁煮熟／生，假設相同）；' + PLANT_NO_CHOLESTEROL,
    # Vegetables
    'cucumber': PLANT_NO_CHOLESTEROL,
    'daikon': PLANT_NO_CHOLESTEROL,
    'bell_pepper': PLANT_NO_CHOLESTEROL,
    'wood_ear': PLANT_NO_CHOLESTEROL,
    'taro': 'B0500302 各項都有資料',
    'kimchi': 'R4400301 各項都有資料',
    'green_beans': PLANT_NO_CHOLESTEROL,
    'bamboo_shoot': PLANT_NO_CHOLESTEROL,
    # Staples and noodles
    'pasta': 'USDA 20121 各項都有資料',
    'udon': 'R2001301 各項都有資料',
    'glass_noodles': '÷ 3.5；糖沒有資料；' + LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'flat_rice_noodles': PLANT_NO_CHOLESTEROL,
    'rice_cake': PLANT_NO_CHOLESTEROL,
    'sweet_bun': '兩筆平均；以麵粉、豆沙、芋頭為主，膽固醇以 0 計（R2300301 記 0）',
    'congee': 'R0100101 各項都有資料',
    # Sauces
    'coconut_milk': PLANT_NO_CHOLESTEROL,
    'tomato_sauce': PLANT_NO_CHOLESTEROL,
    'cream_sauce': 'P1001101 各項都有資料',
    'pesto': 'P1001201 各項都有資料',
    'black_pepper_sauce': 'P1002801 各項都有資料',
    'mushroom_sauce': '糖、膽固醇沒有資料（含肉骨醬）',
    'sesame_paste': 'C1610102 各項都有資料',
    # Drinks
    'rice_milk': '糖用 R1300201 保久米漿',
    'winter_melon_tea': '糖未分析：冬瓜加糖，碳水 8.3 g 都算糖；脂肪未分析，以 0 計',
    'sugarcane_juice': PLANT_NO_CHOLESTEROL,
    'apple_juice': PLANT_NO_CHOLESTEROL,
    'yakult': '乳製品，膳食纖維 0',
    'cocoa_milk': 'L1000101 各項都有資料',
    'oat_milk': PLANT_NO_CHOLESTEROL,
    'sports_drink': '糖未分析：碳水 7.0 g 都算糖；脂肪未分析，以 0 計',
    'diet_soda': '碳水 0.3 g，糖以 0 計；蛋白質、脂肪未分析，以 0 計',
    'water': '水沒有熱量和營養素',
    # Desserts and toppings (sugar syrup comes from the method sweet_soup)
    'jelly_topping': 'Q2100102 各項都有資料',
    'pudding': '乳、蛋、糖漿，膳食纖維以 0 計',
    'douhua': PLANT_NO_CHOLESTEROL,
    'taro_balls': 'R4100101 各項都有資料（未烹調）',
    'cream': '乳製品，膳食纖維 0',
    # ---- meats (2026-11-26, docs/nutrition_model_v0.md section 9) ----
    'chicken_thigh': '÷ 0.75；I0404501 各項都有資料',
    'chicken_wing': '÷ 0.75；碳水 0 g，糖以 0 計；' + ANIMAL_NO_FIBER,
    'chicken_skin': '÷ 0.75；I0421001 各項都有資料',
    'chicken_gizzard': '÷ 0.75；' + '碳水 ≤ 0.5 g，糖以 0 計；' + ANIMAL_NO_FIBER,
    'chicken_heart': '÷ 0.75；' + '碳水 ≤ 0.5 g，糖以 0 計；' + ANIMAL_NO_FIBER,
    'chicken_liver': '÷ 0.75；' + '糖沒有資料；' + ANIMAL_NO_FIBER,
    'chicken_feet': '不除產率；' + ANIMAL_NO_FIBER,
    'turkey': '÷ 0.75；碳水 0 g，糖以 0 計；' + ANIMAL_NO_FIBER,
    'pork_shoulder': '÷ 0.75；' + ANIMAL_NO_FIBER,
    'pork_jowl': '÷ 0.75；' + ANIMAL_NO_FIBER,
    'pork_lean': '÷ 0.75；' + ANIMAL_NO_FIBER,
    'pork_tenderloin': '÷ 0.75；' + ANIMAL_NO_FIBER,
    'pork_ribs': '÷ 0.75；' + ANIMAL_NO_FIBER,
    'pork_knuckle': '碳水 0 g，糖以 0 計；' + ANIMAL_NO_FIBER,
    'pork_intestine': '÷ 0.75；' + '糖沒有資料；' + ANIMAL_NO_FIBER,
    'pork_stomach': '糖沒有資料；' + ANIMAL_NO_FIBER,
    'pig_blood': ANIMAL_NO_FIBER,
    'pork_kidney': '÷ 0.75；' + '糖沒有資料；' + ANIMAL_NO_FIBER,
    'pork_heart': '÷ 0.75；' + '糖沒有資料；' + ANIMAL_NO_FIBER,
    'pork_ear': '÷ 0.75；' + ANIMAL_NO_FIBER,
    'pork_tongue': '÷ 0.75；' + '碳水 ≤ 0.5 g，糖以 0 計；' + ANIMAL_NO_FIBER,
    'beef_brisket': '兩筆平均 ÷ 0.70；糖沒有資料；' + ANIMAL_NO_FIBER,
    'beef_steak': '三筆平均 ÷ 0.70；腓力缺的糖以 0 計（碳水 0.1 g）；' + ANIMAL_NO_FIBER,
    'beef_short_rib': '÷ 0.70；' + ANIMAL_NO_FIBER,
    'beef_tripe': '÷ 0.75；' + '碳水 ≤ 0.5 g，糖以 0 計；' + ANIMAL_NO_FIBER,
    'lamb': '兩筆平均 ÷ 0.75；綿羊缺的糖以 0 計（碳水 0 g）；' + ANIMAL_NO_FIBER,
    'goose': '÷ 0.75；' + '糖沒有資料；' + ANIMAL_NO_FIBER,
    'duck_wing': '÷ 0.75；' + ANIMAL_NO_FIBER,
    'duck_gizzard': '÷ 0.75；' + '碳水 ≤ 0.5 g，糖以 0 計；' + ANIMAL_NO_FIBER,
    'duck_intestine': '÷ 0.75；' + ANIMAL_NO_FIBER,
    'jerky': '三筆平均；膳食纖維沒有資料（含糖、果醬醃料）',
    'chinese_bacon': ANIMAL_NO_FIBER,
    'luncheon_meat': 'USDA 7908 各項都有資料',
    # ---- seafood (2026-11-26, docs/nutrition_model_v0.md section 10) ----
    'tilapia': '糖沒有資料；' + ANIMAL_NO_FIBER,
    'cod': '兩筆平均 ÷ 0.80；' + ANIMAL_NO_FIBER,
    'saury': '÷ 0.80；' + ANIMAL_NO_FIBER,
    'hairtail': '÷ 0.80；碳水 0 g，糖以 0 計；' + ANIMAL_NO_FIBER,
    'swordfish': '÷ 0.80；糖沒有資料；' + ANIMAL_NO_FIBER,
    'sea_bass': '÷ 0.80；' + ANIMAL_NO_FIBER,
    'pomfret': '÷ 0.80；' + ANIMAL_NO_FIBER,
    'milkfish_belly': '÷ 0.80；' + ANIMAL_NO_FIBER,
    'spanish_mackerel': '÷ 0.80；糖沒有資料；' + ANIMAL_NO_FIBER,
    'salmon_sashimi': ANIMAL_NO_FIBER,
    'tuna_sashimi': '碳水 0 g，糖以 0 計；' + ANIMAL_NO_FIBER,
    'eel': '膳食纖維沒有資料（含蒲燒醬）',
    'whitebait': '糖沒有資料；' + ANIMAL_NO_FIBER,
    'dried_small_fish': '碳水 0 g，糖以 0 計；' + ANIMAL_NO_FIBER,
    'shishamo': '÷ 0.80；J0416601 各項都有資料',
    'oyster': '÷ 0.80；' + ANIMAL_NO_FIBER,
    'oyster_omelette': 'R3000301 各項都有資料',
    'crab': '÷ 0.80；糖沒有資料；' + ANIMAL_NO_FIBER,
    'crab_stick': '膳食纖維沒有資料（含澱粉）；膽固醇沒有資料',
    'scallop': '÷ 0.80；' + ANIMAL_NO_FIBER,
    'mussel': '÷ 0.80；糖沒有資料；' + ANIMAL_NO_FIBER,
    'octopus': '÷ 0.80；糖沒有資料；飽和脂肪沒有資料；' + ANIMAL_NO_FIBER,
    'small_squid': '÷ 0.80；糖沒有資料；' + ANIMAL_NO_FIBER,
    'squid_ball': 'R6100101 各項都有資料',
    'shrimp_ball': '糖沒有資料；膳食纖維沒有資料（含澱粉）',
    'kamaboko': 'R6700301 各項都有資料',
    'dried_shrimp': ANIMAL_NO_FIBER,
    # ---- vegetables (2026-12-23, docs/nutrition_model_v0.md section 11) ----
    'cauliflower': LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'baby_broccoli': PLANT_NO_CHOLESTEROL,
    'asparagus': 'E17002 各項都有資料',
    'water_bamboo': PLANT_NO_CHOLESTEROL,
    'baby_corn': PLANT_NO_CHOLESTEROL,
    'celery': '缺的糖用 E3700301 西洋芹菜；' + LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'burdock': PLANT_NO_CHOLESTEROL,
    'lotus_root': PLANT_NO_CHOLESTEROL,
    'chinese_yam': 'B01002 各項都有資料',
    'kohlrabi': PLANT_NO_CHOLESTEROL,
    'water_chestnut': PLANT_NO_CHOLESTEROL,
    'beetroot': PLANT_NO_CHOLESTEROL,
    'cabbage': LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'red_cabbage': LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'napa_cabbage': PLANT_NO_CHOLESTEROL,
    'small_pak_choi': PLANT_NO_CHOLESTEROL,
    'bok_choy': PLANT_NO_CHOLESTEROL,
    'water_spinach': PLANT_NO_CHOLESTEROL,
    'spinach': PLANT_NO_CHOLESTEROL,
    'sweet_potato_leaves': PLANT_NO_CHOLESTEROL,
    'yu_choy': PLANT_NO_CHOLESTEROL,
    'leaf_lettuce': PLANT_NO_CHOLESTEROL,
    'iceberg_lettuce': LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'gai_lan': PLANT_NO_CHOLESTEROL,
    'amaranth': '兩筆平均；糖、飽和脂肪只有 E4800201 紅莧菜有資料；' + PLANT_NO_CHOLESTEROL,
    'garland_chrysanthemum': PLANT_NO_CHOLESTEROL,
    'mustard_greens': PLANT_NO_CHOLESTEROL,
    'chayote_shoots': '糖沒有資料；' + LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'water_snowflake': PLANT_NO_CHOLESTEROL,
    'garlic_chives': PLANT_NO_CHOLESTEROL,
    'gynura': '糖沒有資料；飽和脂肪沒有資料；' + PLANT_NO_CHOLESTEROL,
    'pea_shoots': PLANT_NO_CHOLESTEROL,
    'luffa': PLANT_NO_CHOLESTEROL,
    'winter_melon': PLANT_NO_CHOLESTEROL,
    'bitter_melon': PLANT_NO_CHOLESTEROL,
    'zucchini': '兩筆平均；糖沒有資料；' + LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'large_cucumber': LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'chayote': PLANT_NO_CHOLESTEROL,
    'bottle_gourd': PLANT_NO_CHOLESTEROL,
    'snow_peas': PLANT_NO_CHOLESTEROL,
    'sugar_snap_peas': PLANT_NO_CHOLESTEROL,
    'green_peas': PLANT_NO_CHOLESTEROL,
    'long_beans': PLANT_NO_CHOLESTEROL,
    'lima_beans': PLANT_NO_CHOLESTEROL,
    'soybean_sprouts': PLANT_NO_CHOLESTEROL,
    'okra': PLANT_NO_CHOLESTEROL,
    'shiitake': PLANT_NO_CHOLESTEROL,
    'enoki': PLANT_NO_CHOLESTEROL,
    'king_oyster_mushroom': PLANT_NO_CHOLESTEROL,
    'shimeji': PLANT_NO_CHOLESTEROL,
    'oyster_mushroom': PLANT_NO_CHOLESTEROL,
    'button_mushroom': PLANT_NO_CHOLESTEROL,
    'white_fungus': 'G0200101 各項都有資料',
    'wakame': 'USDA 11669 各項都有資料',
    'nori': 'F0210101 各項都有資料',
    # ---- TFND 2025 UPDATE1 expansion (2026-12-25, docs/nutrition_model_v0.md section 12) ----
    'mountain_fern': PLANT_NO_CHOLESTEROL,
    'vegetable_fern': PLANT_NO_CHOLESTEROL + '；' + '糖、飽和脂肪沒有資料',
    'malabar_spinach': PLANT_NO_CHOLESTEROL + '；' + '糖、飽和脂肪沒有資料',
    'madeira_vine': PLANT_NO_CHOLESTEROL,
    'scallion': PLANT_NO_CHOLESTEROL,
    'alfalfa_sprouts': PLANT_NO_CHOLESTEROL,
    'red_bell_pepper': PLANT_NO_CHOLESTEROL,
    'yellow_bell_pepper': PLANT_NO_CHOLESTEROL + '；' + '糖、飽和脂肪沒有資料',
    'thai_basil': PLANT_NO_CHOLESTEROL,
    'cilantro': PLANT_NO_CHOLESTEROL + '；' + '糖、飽和脂肪沒有資料',
    'garlic': PLANT_NO_CHOLESTEROL,
    'jicama': PLANT_NO_CHOLESTEROL,
    'water_caltrop': PLANT_NO_CHOLESTEROL,
    'straw_mushroom': PLANT_NO_CHOLESTEROL,
    'maitake': LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'abalone_mushroom': PLANT_NO_CHOLESTEROL + '；' + '糖沒有資料',
    'golden_oyster_mushroom': PLANT_NO_CHOLESTEROL,
    'lions_mane_mushroom': PLANT_NO_CHOLESTEROL,
    'wax_apple': PLANT_NO_CHOLESTEROL,
    'sugar_apple': PLANT_NO_CHOLESTEROL,
    'passion_fruit': PLANT_NO_CHOLESTEROL,
    'melon': PLANT_NO_CHOLESTEROL,
    'pear': PLANT_NO_CHOLESTEROL,
    'peach': PLANT_NO_CHOLESTEROL,
    'lychee': PLANT_NO_CHOLESTEROL,
    'longan': PLANT_NO_CHOLESTEROL,
    'pomelo': PLANT_NO_CHOLESTEROL,
    'grapefruit': PLANT_NO_CHOLESTEROL,
    'avocado': PLANT_NO_CHOLESTEROL,
    'blueberry': PLANT_NO_CHOLESTEROL,
    'starfruit': LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'jujube': PLANT_NO_CHOLESTEROL,
    'persimmon': LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'mulberry': PLANT_NO_CHOLESTEROL,
    'almonds': PLANT_NO_CHOLESTEROL,
    'walnuts': PLANT_NO_CHOLESTEROL,
    'cashews': PLANT_NO_CHOLESTEROL,
    'pistachios': 'C0710101 各項都有資料',
    'macadamia': PLANT_NO_CHOLESTEROL,
    'chia_seeds': 'C1505101 各項都有資料',
    'flax_seeds': PLANT_NO_CHOLESTEROL,
    'black_sesame': 'C1610202 各項都有資料',
    'low_fat_milk': 'L0106101 各項都有資料',
    'black_soy_milk': PLANT_NO_CHOLESTEROL,
    'potsticker': 'R2201401 各項都有資料',
    'xiaolongbao': '糖沒有資料',
    'shaobing': '糖沒有資料',
    'chive_box': 'R2800101 各項都有資料',
    'shumai': '糖沒有資料',
    'zongzi': '糖沒有資料',
    'pickled_mustard': PLANT_NO_CHOLESTEROL,
    'zha_cai': PLANT_NO_CHOLESTEROL,
    'peanut_gluten': 'R4900101 各項都有資料',
    'seitan_roll': PLANT_NO_CHOLESTEROL + '；' + '糖沒有資料',
    'sesame_tangyuan': 'R0900101 各項都有資料',
    'mullet_roe': 'R7500802 各項都有資料',
    'sea_cucumber': ANIMAL_NO_FIBER,
    'lobster': '÷ 0.80' + '；' + ANIMAL_NO_FIBER + '；' + '糖沒有資料',
    'sakura_shrimp': ANIMAL_NO_FIBER,
    # ---- everyday foods (2026-12-26, docs/nutrition_model_v0.md section 13) ----
    # Eggs, tofu, beans
    'salted_egg': ANIMAL_NO_FIBER,
    'tea_egg': ANIMAL_NO_FIBER,
    'quail_egg': '鉀照原值，比生的 K0300101（167 mg）低很多；' + ANIMAL_NO_FIBER,
    'steamed_egg': '糖沒有資料；' + ANIMAL_NO_FIBER,
    'tamagoyaki': '日本食品標準成分表 12018 各項都有資料（依食譜推算的值）；糖是葡萄糖、果糖、蔗糖相加',
    'soft_tofu': PLANT_NO_CHOLESTEROL,
    'fresh_tofu_skin': PLANT_NO_CHOLESTEROL,
    'frozen_tofu': PLANT_NO_CHOLESTEROL,
    'vegetarian_meat': 'R4800101 各項都有資料',
    'natto': 'USDA 16113 各項都有資料',
    # Rice, noodles, bread, snacks
    'mixed_grain_rice': '× 41.0/77.8（生米到熟飯）；' + PLANT_NO_CHOLESTEROL,
    'oatmeal': '× 71/379（USDA 煮熟／乾）；' + PLANT_NO_CHOLESTEROL,
    'rolled_oats': PLANT_NO_CHOLESTEROL,
    'mee_sua': '× 131/356（USDA 煮熟／乾）；鈉、鉀會溶進煮麵水，改用同兩列的比例 161/1840、29/164；' + PLANT_NO_CHOLESTEROL,
    'yi_noodles': '× 131/288（USDA 煮熟／沒煮）；鈉、鉀會溶進煮麵水，改用同兩列的比例 6/26、24/179；糖、飽和脂肪沒有資料',
    'fried_yi_noodles': '× 0.4（泡開，同熱量）；糖沒有資料',
    'soba': PLANT_NO_CHOLESTEROL,
    'mi_tai_mu': '糖沒有資料；' + PLANT_NO_CHOLESTEROL,
    'french_bread': 'USDA 18029 各項都有資料；鐵含美國麵粉強化的，台灣的會低一些',
    'pizza': 'R2600101 各項都有資料',
    'pan_fried_bun': 'R2800301 各項都有資料',
    # Sauces and toppings
    'ketchup': '糖沒有資料；' + LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'soy_paste': '脂肪、膳食纖維、飽和脂肪用 P0700801 黑豆油膏；糖沒有資料；' + PLANT_NO_CHOLESTEROL,
    'sweet_chili_sauce': '糖沒有資料；' + LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'shacha_sauce': '糖沒有資料',
    'chili_sauce': '糖沒有資料；' + PLANT_NO_CHOLESTEROL,
    'miso_paste': PLANT_NO_CHOLESTEROL,
    'miso_soup': '× 7%（湯裡味噌的比例，假設值）；' + PLANT_NO_CHOLESTEROL,
    'honey': 'USDA 19296 各項都有資料',
    'shredded_cheese': '乳製品，膳食纖維 0',
    'fried_shallots': '糖沒有資料；' + PLANT_NO_CHOLESTEROL,
    'peanut_powder': '飽和脂肪：C1710101 熟花生 9.1 g × 33.8/43.9（脂肪比例）；糖沒有資料；' + PLANT_NO_CHOLESTEROL,
    'white_sesame': 'C1610102 各項都有資料',
    'chili_pepper': PLANT_NO_CHOLESTEROL,
    'ginger': PLANT_NO_CHOLESTEROL,
    'lemon': PLANT_NO_CHOLESTEROL,
    # Pickles and vegetables
    'taiwanese_kimchi': PLANT_NO_CHOLESTEROL,
    'preserved_radish': '鈉是沒洗過的 3279 mg，實際吃到的會低一些；糖、飽和脂肪沒有資料；' + PLANT_NO_CHOLESTEROL,
    'snow_cabbage': '鈉沒有資料：TFDA 的 14 mg 是新鮮的菜，店裡的多半用鹽醃過；' + PLANT_NO_CHOLESTEROL,
    'braised_bamboo': PLANT_NO_CHOLESTEROL,
    'daylily': PLANT_NO_CHOLESTEROL,
    'yellow_chives': '糖沒有資料；' + LOW_FAT_NO_SAT_FAT + '；' + PLANT_NO_CHOLESTEROL,
    'green_garlic': PLANT_NO_CHOLESTEROL,
    # Seafood, offal
    'chikuwa': '日本食品標準成分表 10381 各項都有資料；糖是葡萄糖、果糖、蔗糖、麥芽糖相加',
    'fish_roe': '糖沒有資料；' + ANIMAL_NO_FIBER,
    'dried_tiny_shrimp': '糖沒有資料；' + ANIMAL_NO_FIBER,
    'pork_skin': '不除產率；' + ANIMAL_NO_FIBER,
    'pork_small_intestine': '÷ 0.75；' + ANIMAL_NO_FIBER,
    'beef_tongue': 'USDA 13340 各項都有資料',
}

# key: (name, oil g per 100 g (low, high), sugar g per 100 g (low, high), source note)
COOKING_METHODS = {
    'none': ('生食／不另外調理', (D(0), D(0)), (D(0), D(0)), '—'),
    'boiled_or_steamed': ('水煮／蒸', (D(0), D(0)), (D(0), D(0)), '—'),
    'blanched_with_oil': ('燙青菜淋油', (D(2), D(5)), (D(0), D(0)), '營養師：燙青菜常淋油，不一定比炒的少（edh.tw）'),
    'stir_fried': ('炒', (D(3), D(8)), (D(0), D('0.5')), '約 100 g 炒青菜用 5 g 油（edh.tw）；一小盤用約 3 小匙油（TVBS）'),
    'pan_fried': ('煎', (D(2), D(5)), (D(0), D(0)), 'TFDA 荷包蛋加 1 小匙油 192 vs 不加油 162 kcal，約多 3.4 g 油'),
    'deep_fried': ('炸', (D(10), D(20)), (D(0), D(0)), '炸雞排、裹粉炸物吸油約 10–20%（The Standard）；裹粉炸魚約 12%（美國專利）'),
    'braised': ('滷／紅燒', (D(0), D(2)), (D(2), D(4)), '滷肉食譜每 600 g 豬肉用約 60 g 冰糖、80 g 醬油（三立新聞）；肉約吸收 1/4–1/2'),
    'thickened_gravy': ('燴／勾芡', (D('0.5'), D('2.5')), (D('0.5'), D('1.5')),
                        '以高湯／水加太白粉勾芡燴煮（如燴飯、滑蛋燴飯、勾芡蓋飯），用油低於乾炒（約 0.5–2.5 g 油 / 100 g），微甜調味（約 0.5–1.5 g 糖 / 100 g）'),
    'soup': ('煮湯', (D('0.5'), D(2)), (D(0), D('0.5')), '假設值：湯面浮油'),
    'sweet_sauce': ('糖醋／甜醬', (D(2), D(5)), (D(5), D(10)), '假設值：糖醋醬含糖高'),
    # Drink sweetness (手搖飲甜度): added sugar per 100 g of what is in the cup, ice included. TFDA measured large
    # cups (about 700 mL) without ice; a shop doses the syrup per cup, so with ice the cup holds about the same sugar.
    # Added sugar = TFDA total sugar minus what the drink holds unsweetened (the creamer's 0.7 g in milk tea).
    'drink_no_sugar': ('飲料：無糖', (D(0), D(0)), (D(0), D(0)), '不另外加糖'),
    'drink_light_sugar': ('飲料：微糖', (D(0), D(0)), (D('3.1'), D('4.9')),
                          'TFDA 現調飲料（大杯約 700 mL，去冰）加的糖 g / 100 g：O0701001 烏龍茶 3.6、O0701701 烏龍奶茶 '
                          '3.8 − 0.7、O0702001 珍珠奶茶 5.6 − 0.7；台大羅宇軒團隊：微糖約 25 g（÷ 700 ≈ 3.6）'),
    'drink_half_sugar': ('飲料：半糖', (D(0), D(0)), (D('4.0'), D('6.6')),
                         'TFDA O0701101 烏龍茶 4.9、O0701801 烏龍奶茶 4.7 − 0.7、O0702101 珍珠奶茶 6.4 − 0.7；'
                         '台大：半糖約 35 g，700 mL 實測平均 46.5 g（÷ 700 ≈ 5.0、6.6）'),
    'drink_less_sugar': ('飲料：少糖', (D(0), D(0)), (D('4.9'), D('8.2')),
                         '假設：介於半糖與全糖之間（TFDA 烏龍茶半糖 4.9、全糖 8.2）'),
    'drink_full_sugar': ('飲料：全糖', (D(0), D(0)), (D('7.1'), D('8.2')),
                         'TFDA O0701201 烏龍茶 8.2、O0701901 烏龍奶茶 8.6 − 0.7、O0702201 珍珠奶茶 8.8 − 0.7；'
                         '台大：全糖超過 50 g（÷ 700 ≈ 7.1）'),
    'drink_sugar_unknown': ('飲料：甜度看不出來', (D(0), D(0)), (D(0), D('8.2')),
                            '假設：從無糖到全糖（全糖上限同上）'),
    # Dessert syrup (糖水) poured on 豆花, 仙草, 刨冰 and sweet soups, per 100 g of the bowl.
    'sweet_soup': ('甜湯／糖水', (D(0), D(0)), (D('8.3'), D('12.3')),
                   'TFDA Q2104101 豆花（花生，含糖水）12.8 − Q2104201 傳統豆花（未加糖）0.5 ＝ 12.3；O0702801 冬瓜茶 8.3、'
                   'O0200201 仙草蜜碳水 8.8 g / 100 g'),
}

# Sodium from salt and sauces, mg per 100 g of food (low, high), per cooking method. Like the oil and sugar, it is a
# recipe prior and is skipped for ingredients whose TFDA value already includes the cooking.
_SALT = SALT_SODIUM_MG_PER_G
SEASONING_SODIUM = {
    'none': ((D(0), D(0)), '不另外調味'),
    'boiled_or_steamed': ((D(0), D(0)), '不另外加鹽；沾醬沒有算'),
    'blanched_with_oil': ((5 * D('40.5'), 10 * D('40.5')),
                          '假設每 100 g 淋 5–10 g 醬油膏 × TFDA P0700701 醬油膏 4050 mg / 100 g'),
    'stir_fried': ((D('0.5') * _SALT, D(520)),
                   '下限維持 0.5 g 鹽（196.5 mg）；上限 520 mg 依開源食譜 n=39（P25–P75 304–750 mg/100g）考量盤底殘汁取約 70% 吸附率估算；對照 TFDA R2100101 炒板條 307 mg'),
    'pan_fried': ((D(0), D(380)),
                  '下限維持 0（無鹽煎蛋；TFDA 煎蛋不加油 145 mg 與 K01001 雞蛋 138 mg 相近）；上限 380 mg 考量煎魚／煎肉排／蔥蛋常見醃漬與椒鹽，依開源食譜 n=18（P25–P75 247–585 mg/100g）折計吸附率取保守上限'),
    'deep_fried': ((D(0), D('0.5') * _SALT), '假設醃料 0–0.5 g 鹽；裹粉本身的鈉已算在裹粉食材'),
    'braised': ((D(187) - D(69), D(1278) - D(124)),
                'TFDA：R5101101 滷豬腳 187 − I0322201 生豬後腳 69 = 118；K0120102 雞滷蛋（現煮）1278 − K0111101 雞水煮蛋 124 = 1154'),
    'thickened_gravy': ((D('0.5') * _SALT, D('1.0') * _SALT),
                        '勾芡／燴煮之醬油與鹽調味，假設每 100 g 固體約 0.5–1 g 鹽（約 197–393 mg 鈉）'),
    'soup': ((D('0.5') * _SALT, 1 * _SALT), '假設每 100 g 湯 0.5–1 g 鹽；對照 TFDA R2100401 擔仔麵（去湯）312 mg'),
    'sweet_sauce': ((D('0.10') * 1858, D('0.20') * 1858), '假設醬汁佔 10–20% × TFDA P1003401 糖醋醬 1858 mg / 100 g'),
    **{key: ((D(0), D(0)), '飲料不加鹽') for key in ('drink_no_sugar', 'drink_light_sugar', 'drink_half_sugar',
                                                 'drink_less_sugar', 'drink_full_sugar', 'drink_sugar_unknown')},
    'sweet_soup': ((D(0), D(0)), '甜湯不加鹽'),
}

# A food photographed whole or still in its peel, rind or core (shape 'whole': a banana, an apple, an orange, corn on
# the cob, a watermelon wedge) is weighed from its outline, so its grams include parts nobody eats. Its density then
# becomes edible grams per mL: WHOLE_DENSITY (most fresh fruit is close to water; an assumption) x (1 - the TFDA
# refuse rate 廢棄率 of the same row). Foods not listed (bread, buns, eggs) are eaten whole at their usual density.
WHOLE_DENSITY = D('0.95')
WHOLE_REFUSE = {  # percent, TFDA 廢棄率 of the row each ingredient uses
    'banana': D('35.3'), 'guava': D('20.9'), 'apple': D('17.8'), 'orange': D('30.8'), 'watermelon': D('43.7'),
    'papaya': D('24.9'), 'pineapple': D('42.0'), 'grapes': D('19.2'), 'mango': D('25.8'), 'kiwi': D('12.9'),
    'dragon_fruit': D('18.9'), 'cherry_tomato': D('0.9'), 'tangerine': D('22.1'), 'strawberry': D('2.6'),
    'corn': D('38.7'), 'potato': D('11.8'), 'sweet_potato': D('15.5'), 'tomato': D('2.0'),
    'wax_apple': D('10.9'), 'sugar_apple': D('43.8'), 'passion_fruit': D('48.0'), 'melon': D('23.3'),
    'pear': D('26.7'), 'peach': D('7.7'), 'lychee': D('30.4'), 'longan': D('31.0'),
    'pomelo': D('40.4'), 'grapefruit': D('31.7'), 'avocado': D('30.2'), 'starfruit': D('10.5'),
    'jujube': D('8.4'), 'persimmon': D('16.5'), 'mulberry': D('4.3'), 'lemon': D('34.0'),
}

# Meat on the bone photographed as one piece (shape 'whole': a drumstick, chicken wings, spare ribs, pork knuckle), a
# whole fish, or shrimp, crab and shellfish still in the shell is weighed from its outline bone (or shell) and all.
# Edible grams per mL = BONE_IN_DENSITY (a piece of meat with its bone; an assumption, meat is about 1.05 g/mL) x
# (1 - the bone share of the cooked piece). TFDA's 廢棄率 is the bone share of the raw piece, r; the meat loses water in
# cooking (yield y, as in the ingredient row) and the bone does not, so the cooked share is r / (r + y (1 - r)).
# Shells are denser than meat, so shellfish in the shell likely come out low.
BONE_IN_DENSITY = D('1.05')
BONE_IN_RAW = {  # key: (TFDA 廢棄率 %, cooking yield of the ingredient row; 1 when the row is cooked or not divided)
    'chicken': (D('37.9'), D('0.75')),        # I0404302 drumstick
    'chicken_wing': (D('42.4'), D('0.75')),   # I04062
    'chicken_feet': (D('58.2'), D('1')),      # I0420801, not divided by a yield
    'duck': (D('18.9'), D('0.75')),           # I0504101 duck leg
    'duck_wing': (D('57.2'), D('0.75')),      # I0520601
    'pork_ribs': (D('40.9'), D('0.75')),      # I0304301 spare ribs
    'pork_knuckle': (D('37.0'), D('1')),      # R5101101, already stewed
    # seafood (2026-11-26, section 10): a whole fish, and shellfish still in the shell
    'saury': (D('43.9'), D('0.80')),          # J0416501 head, bones and guts
    'hairtail': (D('40.0'), D('0.80')),       # J0413801, also steaks cut across the bone
    'sea_bass': (D('50.4'), D('0.80')),       # J0404501
    'pomfret': (D('45.2'), D('0.80')),        # J0415401
    'shrimp': (D('41.5'), D('0.80')),         # J21009 shell, head and tail
    'crab': (D('66.0'), D('0.80')),           # J2500101 shell
    'clam': (D('75.5'), D('0.80')),           # J3101001 shell
    'mussel': (D('50.0'), D('0.80')),         # J3100501 shell
    'lobster': (D('72.0'), D('0.80')),        # J2101701 shell
}
BONE_IN_REFUSE = {key: (100 * r / (r + y * (100 - r))).quantize(D('0.1')) for key, (r, y) in BONE_IN_RAW.items()}

# Default composition for the known food keys (used when Gemini gives none, and for hand-added dishes). Drinks
# assume normal ice at 25% of the cup (an assumption; Gemini reports the ice it can see) and an unknown sweetness.
DEFAULT_COMPONENTS = {
    'cooked_rice_region': ([('cooked_rice', 100)], 'none'),
    'cooked_noodle_region': ([('noodles', 100)], 'boiled_or_steamed'),
    'visible_fried_egg': ([('egg', 100)], 'pan_fried'),
    'Over-easy egg': ([('egg', 100)], 'pan_fried'),
    'bawan': ([('meatball_bawan', 100)], 'deep_fried'),
    'beef_noodles': ([('noodles', 35), ('clear_broth', 50), ('beef', 12), ('leafy_vegetable', 3)], 'soup'),
    'braised_napa_cabbage': ([('napa_cabbage', 80), ('clear_broth', 20)], 'braised'),
    'braised_pork_over_rice': ([('cooked_rice', 80), ('braised_pork_mince', 20)], 'none'),
    'chicken_mushroom_soup': ([('clear_broth', 70), ('chicken', 25), ('leafy_vegetable', 5)], 'soup'),
    'chinese_pickled_cucumber': ([('pickles', 100)], 'none'),
    'cold_noodle': ([('noodles', 85), ('leafy_vegetable', 15)], 'sweet_sauce'),
    'deep-fried_chicken_cutlets': ([('chicken_cutlet', 85), ('batter_coating', 15)], 'deep_fried'),
    'egg_pancake_roll': ([('pancake_skin', 60), ('egg', 40)], 'pan_fried'),
    'fried-spanish_mackerel_thick_soup': ([('thick_soup', 75), ('spanish_mackerel', 25)], 'deep_fried'),
    'fried_instant_noodles': ([('instant_noodles', 85), ('leafy_vegetable', 15)], 'stir_fried'),
    'fried_rice_noodles': ([('rice_noodles', 85), ('leafy_vegetable', 15)], 'stir_fried'),
    'loofah': ([('luffa', 100)], 'stir_fried'),
    'turkey_rice': ([('cooked_rice', 85), ('turkey', 15)], 'none'),
    'bubble_milk_tea': ([('milk_tea', 60), ('tapioca_pearls', 15), ('ice', 25)], 'drink_sugar_unknown'),
    'milk_tea_drink': ([('milk_tea', 75), ('ice', 25)], 'drink_sugar_unknown'),
    'fresh_milk_tea_drink': ([('fresh_milk_tea', 75), ('ice', 25)], 'drink_sugar_unknown'),
    'tea_drink': ([('tea', 75), ('ice', 25)], 'drink_sugar_unknown'),
    'soy_milk_drink': ([('soy_milk', 100)], 'drink_sugar_unknown'),
    'latte': ([('milk', 70), ('black_coffee', 30)], 'none'),  # TFDA O0700301 拿鐵咖啡（無糖）43 kcal ≈ 0.7 x 63
    'americano': ([('black_coffee', 100)], 'none'),
}


def _bounds(low, high, step=D('1')):
    return low.quantize(step, rounding=ROUND_FLOOR), high.quantize(step, rounding=ROUND_CEILING)


def whole_density(key):
    """Edible grams per mL of a whole item's outline (WHOLE_REFUSE, BONE_IN_REFUSE), or the usual density."""
    if key in WHOLE_REFUSE:
        return (WHOLE_DENSITY * (1 - WHOLE_REFUSE[key] / 100)).quantize(D('0.01'))
    if key in BONE_IN_REFUSE:
        return (BONE_IN_DENSITY * (1 - BONE_IN_REFUSE[key] / 100)).quantize(D('0.01'))
    return INGREDIENTS[key][2]


def _positive_share(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        share = D(str(value).strip())
    except ArithmeticError:
        return None
    return share if share.is_finite() and share > 0 else None


# Layered bowl & staple-specific cooking physics:
# - BASE_STAPLE_KEYS: cooked gelatinized grains/noodles.
# - SAUCE_LIQUID_KEYS: pourable/absorbed liquid sauces, gravies, and broths.
# - CONDIMENT_KEYS: strong sauces, spreads and sprinkles, used by the spoon. They keep the share that was seen: scaled
#   like a gravy, the 8% shacha sauce of a 燴飯 became 22% (+320 kcal), and 3% sesame on rice became 15%.
# - STAPLE_STIR_FRY_OIL: dense cooked staples have much lower specific surface area than leafy greens and are
#   wok-fried in ~350-450 g portions with ~1 Tbsp oil (1.5-3.5 g oil / 100 g), matching TFDA R2100101 炒板條
#   (149 kcal, 4.2 g total fat / 100 g) and USDA FoodData Central Chinese fried rice (174 kcal, 3.0-4.1 g total
#   fat / 100 g), rather than the 3-8 g / 100 g rate measured on 100 g stir-fried leafy greens.
# - STIR_FRIED_RICE_DENSITY: wok-fried rice grains are oil-coated and non-cohesive (粒粒分明), with higher inter-grain
#   air void fraction than compact steamed rice (0.79 g/mL). USDA FoodData Central (SR Legacy 36004, Chinese fried rice
#   without meat) measures 137 g / US cup (0.58 g/mL), with egg/meat fried rice spanning 137-165 g / cup (~0.58-0.70
#   g/mL; grain bulk density 0.65 g/mL puts mixed meat/egg fried rice right at ~0.70 g/mL / 165 g per cup).
# - STAPLE_VOID_FRACTION: packed steamed rice grains (bulk 0.79 g/mL vs solid cooked-grain density ~1.02 g/mL) have
#   ~22% inter-grain air void space; poured liquid sauces/gravies/broths percolate into those pores rather than adding
#   100% separate bulk volume.
BASE_STAPLE_KEYS = frozenset({
    'cooked_rice', 'brown_rice', 'noodles', 'instant_noodles', 'rice_noodles',
    'pasta', 'udon', 'glass_noodles', 'flat_rice_noodles', 'rice_cake', 'congee', 'sticky_rice',
    'mixed_grain_rice', 'oatmeal', 'mee_sua', 'yi_noodles', 'fried_yi_noodles', 'soba', 'mi_tai_mu',
})
SAUCE_LIQUID_KEYS = frozenset({
    'gravy_sauce', 'curry_sauce', 'tomato_sauce', 'cream_sauce', 'pesto',
    'black_pepper_sauce', 'mushroom_sauce', 'coconut_milk', 'clear_broth', 'thick_soup',
    'miso_soup',
})
CONDIMENT_KEYS = frozenset({
    'ketchup', 'soy_paste', 'sweet_chili_sauce', 'chili_sauce', 'shacha_sauce', 'miso_paste', 'sesame_paste',
    'mayonnaise', 'butter', 'peanut_butter', 'jam', 'chocolate_spread', 'condensed_milk', 'honey',
    'peanut_powder', 'white_sesame', 'black_sesame', 'fried_shallots',
})
RICE_GRAIN_KEYS = frozenset({'cooked_rice', 'brown_rice', 'mixed_grain_rice'})
STAPLE_STIR_FRY_OIL = (D('1.5'), D('3.5'))
STIR_FRIED_RICE_DENSITY = D('0.65')
STAPLE_DOMINANT_SHARE = D('0.5')  # >= 50% cooked staple weight -> single-wok staple main (fried rice / noodles)
STAPLE_VOID_FRACTION = D('0.22')  # 1 - 0.79 / 1.02: pore fraction of steamed rice fillable by liquid sauce/broth


def _cooking_oil(key, method_key, *, staple_dominant=False):
    """(low, high) added cooking oil in g / 100 g for one un-cooked-in-TFDA ingredient.

    When a stir-fried dish is a staple-dominant main (fried rice, stir-fried noodles, stir-fried flat rice noodles),
    all mix-ins share the single wok's oil dose (~1.5-3.5 g / 100 g total dish, TFDA R2100101 & USDA fried rice)
    rather than applying the 3-8 g / 100 g leafy-green side-dish rate on top of mixed-in egg or meat bits.
    """
    if method_key == 'stir_fried' and (staple_dominant or key in BASE_STAPLE_KEYS):
        return STAPLE_STIR_FRY_OIL
    return COOKING_METHODS.get(method_key, COOKING_METHODS['none'])[1]


def _skip_hidden_for_ingredient(key, includes_cooking, method_key, n_known):
    """True when recipe-prior hidden oil/sugar/sodium should not be added to this ingredient.

    Skips TFDA rows that already include cooking, plus plain steamed/boiled staples inside multi-ingredient
    thickened_gravy dishes (燴飯/蓋飯/燴麵) where the rice/noodles are un-oiled and the gravy/toppings carry the cooking.
    """
    if includes_cooking:
        return True
    if method_key == 'thickened_gravy' and n_known >= 2 and key in BASE_STAPLE_KEYS:
        return True
    return False


def _method_sodium(method_key, components):
    """(low, high) sodium the recipe adds, mg / 100 g. On blanched greens it is soy paste: not again when that is listed."""
    if method_key == 'blanched_with_oil' and any(key == 'soy_paste' and amount for key, amount in components):
        return D(0), D(0)
    return SEASONING_SODIUM[method_key][0]


def _effective_density(key, method_key, whole):
    """Bulk density (g/mL) accounting for whole-item refuse and loose granular packing of wok-fried rice."""
    if whole:
        return whole_density(key)
    if method_key == 'stir_fried' and key in RICE_GRAIN_KEYS:
        return STIR_FRIED_RICE_DENSITY
    return INGREDIENTS[key][2]


def _dish_bulk_density(known, total, method_key, whole):
    """Effective bulk density (g/mL) of a dish, accounting for liquid percolation into porous cooked-staple voids."""
    weighted = D(0)
    v_staple = v_liquid = v_other = D(0)
    for key, share in known:
        w = share / total
        rho = _effective_density(key, method_key, whole)
        weighted += w * rho
        if key in BASE_STAPLE_KEYS:
            v_staple += w / rho
        elif key in SAUCE_LIQUID_KEYS:
            v_liquid += w / rho
        else:
            v_other += w / rho
    if v_staple > 0 and v_liquid > 0:
        excess_liquid = max(D(0), v_liquid - STAPLE_VOID_FRACTION * v_staple)
        v_total = v_staple + v_other + excess_liquid
        if v_total > 0:
            return min(D('1.05'), (D(1) / v_total)).quantize(D('0.01'))
    return weighted.quantize(D('0.01'))


def food_nutrition(components, method, whole=False):
    """{'density', 'visible_kcal_per_100g', 'hidden_kcal_per_100g': (low, high), 'known_share', 'parts'} or None.

    components: [(ingredient key, share percent)]; unknown keys are left out and reported through known_share.
    parts and method carry the Chinese names; part_keys and method_key the keys, so the page can name them in its
    own language. whole: the food was measured whole or in its peel, so the density counts edible grams only.
    """
    parsed = []
    for entry in components or []:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            continue
        key, raw_share = entry
        share = _positive_share(raw_share)
        if share is not None:
            parsed.append((key, share))
    known = [(key, share) for key, share in parsed if key in INGREDIENTS]
    total = sum((share for _, share in known), D(0))
    if not known or total == 0:
        return None
    method_key = method if method in COOKING_METHODS else 'none'
    sugar = COOKING_METHODS[method_key][2]
    sodium = _method_sodium(method_key, known)
    staple_share = sum((share for key, share in known if key in BASE_STAPLE_KEYS), D(0)) / total
    staple_dominant = staple_share >= STAPLE_DOMINANT_SHARE
    density = _dish_bulk_density(known, total, method_key, whole)
    visible = hidden_low = hidden_high = cooked_share = D(0)
    oil_low = oil_high = D(0)
    protein = fat = carb = D(0)
    micros = {key: D(0) for key, *_ in NUTRIENTS}
    partial = set()
    for key, share in known:
        _, kcal, _, includes_cooking, _ = INGREDIENTS[key]
        weight = share / total
        visible += weight * kcal
        p, f, c = MACROS[key]
        protein, fat, carb = protein + weight * p, fat + weight * f, carb + weight * c
        for (name, *_), value in zip(NUTRIENTS, MICROS[key]):
            if value is None:  # not analysed in TFDA: the food's amount becomes a lower bound
                partial.add(name)
            else:
                micros[name] += weight * value
        if not _skip_hidden_for_ingredient(key, includes_cooking, method_key, len(known)):
            cooked_share += weight
            item_oil = _cooking_oil(key, method_key, staple_dominant=staple_dominant)
            oil_low += weight * item_oil[0]
            oil_high += weight * item_oil[1]
            hidden_low += weight * (item_oil[0] * OIL_KCAL_PER_G + sugar[0] * SUGAR_KCAL_PER_G)
            hidden_high += weight * (item_oil[1] * OIL_KCAL_PER_G + sugar[1] * SUGAR_KCAL_PER_G)
    stated = sum((share for _, share in parsed), D(0))
    return {'density': density, 'visible_kcal_per_100g': visible.quantize(D('0.1')),
            'hidden_kcal_per_100g': (hidden_low.quantize(D('0.1')), hidden_high.quantize(D('0.1'))),
            'known_share': (total / stated).quantize(D('0.01')) if stated else D(0),
            'parts': [(INGREDIENTS[key][0], int(share)) for key, share in known],
            'part_keys': [key for key, _ in known],
            'macros_per_100g': {'protein': protein, 'fat': fat, 'carb': carb},
            'hidden_fat_g_per_100g': (oil_low, oil_high),
            'hidden_sugar_g_per_100g': (cooked_share * sugar[0], cooked_share * sugar[1]),
            'nutrients_per_100g': micros, 'nutrients_partial': sorted(partial),
            'hidden_sat_fat_g_per_100g': (oil_low * OIL_SAT_FAT_PER_G, oil_high * OIL_SAT_FAT_PER_G),
            'hidden_sodium_mg_per_100g': (cooked_share * sodium[0], cooked_share * sodium[1]),
            'method': COOKING_METHODS[method_key][0],
            'method_key': method_key, 'whole': bool(whole)}


def energy_for_grams(grams, nutrition):
    """(visible kcal interval, hidden kcal interval) for a grams interval {'low','mid','high'}."""
    visible = {k: (grams[k] * nutrition['visible_kcal_per_100g'] / 100).quantize(D('1')) for k in ('low', 'mid', 'high')}
    low, high = nutrition['hidden_kcal_per_100g']
    hidden_low, hidden_high = _bounds(grams['low'] * low / 100, grams['high'] * high / 100)
    hidden_mid = (grams['mid'] * (low + high) / 2 / 100).quantize(D('1'))
    return visible, {'low': hidden_low, 'mid': hidden_mid, 'high': hidden_high}


def macros_for_grams(grams, nutrition):
    """Point estimate {'protein', 'carb', 'fat'} in grams for the middle weight, hidden oil and sugar included."""
    mid = grams['mid'] / 100
    m = nutrition['macros_per_100g']
    fat = m['fat'] + sum(nutrition['hidden_fat_g_per_100g']) / 2
    carb = m['carb'] + sum(nutrition['hidden_sugar_g_per_100g']) / 2
    return {'protein': (m['protein'] * mid).quantize(D('0.1')), 'carb': (carb * mid).quantize(D('0.1')),
            'fat': (fat * mid).quantize(D('0.1'))}


def _q(value, step):
    return value.quantize(step, rounding=ROUND_HALF_UP)


def nutrients_for_grams(grams, nutrition):
    """Other nutrients for the middle weight: {key: {'visible', 'hidden', 'hidden_low', 'hidden_high', 'partial'}}.

    visible comes from the ingredients (TFDA); hidden is the recipe part (oil -> saturated fat, added sugar ->
    sugar, seasoning -> sodium) as the middle of its range, with the range alongside. partial means an ingredient
    has no TFDA value for this nutrient, so the real amount can only be higher.
    """
    mid = grams['mid'] / 100
    recipe = {'sugar_g': nutrition['hidden_sugar_g_per_100g'], 'sat_fat_g': nutrition['hidden_sat_fat_g_per_100g'],
              'sodium_mg': nutrition['hidden_sodium_mg_per_100g']}
    out = {}
    for key, _, _, step in NUTRIENTS:
        low, high = recipe.get(key, (D(0), D(0)))
        out[key] = {'visible': _q(nutrition['nutrients_per_100g'][key] * mid, step),
                    'hidden': _q((low + high) / 2 * mid, step),
                    'hidden_low': _q(low * mid, step), 'hidden_high': _q(high * mid, step),
                    'partial': key in nutrition['nutrients_partial']}
    return out


def empty_nutrients():
    return {key: {'visible': D(0), 'hidden': D(0), 'hidden_low': D(0), 'hidden_high': D(0), 'partial': False}
            for key, *_ in NUTRIENTS}


def add_nutrients(total, part):
    """Add one dish's nutrients_for_grams result into a running total (returns a new dict)."""
    return {key: {**{field: total[key][field] + part[key][field] for field in ('visible', 'hidden', 'hidden_low',
                                                                              'hidden_high')},
                  'partial': total[key]['partial'] or part[key]['partial']} for key in total}


def nutrition_for_ingredients(ingredient_grams, method='none', whole=False):
    """Exact TFDA nutrition from [(ingredient_key, grams), ...], with recipe-based cooking additions kept apart.

    Returns {'grams', 'kcal', 'hidden_kcal', 'macros', 'nutrients', 'nutrition', 'known_share'}.
    Blank TFDA nutrient cells stay None (never 0) and flag that nutrient partial ('≥').
    """
    parsed = []
    for entry in ingredient_grams or []:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            continue
        key, raw_grams = entry
        if isinstance(raw_grams, bool) or raw_grams is None:
            continue
        try:
            grams = D(str(raw_grams).strip())
        except ArithmeticError:
            continue
        if grams.is_finite() and grams >= 0:
            parsed.append((key, grams))

    known = [(key, g) for key, g in parsed if key in INGREDIENTS]
    total_all = sum((g for _, g in parsed), D(0))
    total_known = sum((g for _, g in known), D(0))
    method_key = method if method in COOKING_METHODS else 'none'
    sugar = COOKING_METHODS[method_key][2]
    sodium = _method_sodium(method_key, known)
    staple_dominant = (total_known > 0
                       and sum((g for key, g in known if key in BASE_STAPLE_KEYS), D(0)) / total_known >= STAPLE_DOMINANT_SHARE)

    visible_kcal = hidden_low = hidden_high = D(0)
    protein = fat = carb = D(0)
    hidden_fat = hidden_sugar = D(0)
    hidden_sat_low = hidden_sat_high = D(0)
    hidden_sug_low = hidden_sug_high = D(0)
    hidden_sod_low = hidden_sod_high = D(0)
    micros = {k: D(0) for k, *_ in NUTRIENTS}
    partial = set()

    positive_known_count = sum(1 for _, g in known if g > 0)
    for key, grams in known:
        if grams == 0:
            continue
        factor = grams / 100
        _, kcal_100, _, includes_cooking, _ = INGREDIENTS[key]
        visible_kcal += factor * kcal_100
        p, f, c = MACROS[key]
        protein += factor * p
        fat += factor * f
        carb += factor * c
        for (nut_key, *_), value in zip(NUTRIENTS, MICROS[key]):
            if value is None:
                partial.add(nut_key)
            else:
                micros[nut_key] += factor * value
        if not _skip_hidden_for_ingredient(key, includes_cooking, method_key, positive_known_count):
            item_oil = _cooking_oil(key, method_key, staple_dominant=staple_dominant)
            hidden_low += factor * (item_oil[0] * OIL_KCAL_PER_G + sugar[0] * SUGAR_KCAL_PER_G)
            hidden_high += factor * (item_oil[1] * OIL_KCAL_PER_G + sugar[1] * SUGAR_KCAL_PER_G)
            hidden_fat += factor * (item_oil[0] + item_oil[1]) / 2
            hidden_sugar += factor * (sugar[0] + sugar[1]) / 2
            hidden_sat_low += factor * item_oil[0] * OIL_SAT_FAT_PER_G
            hidden_sat_high += factor * item_oil[1] * OIL_SAT_FAT_PER_G
            hidden_sug_low += factor * sugar[0]
            hidden_sug_high += factor * sugar[1]
            hidden_sod_low += factor * sodium[0]
            hidden_sod_high += factor * sodium[1]

    if total_known < total_all:
        partial.update(k for k, *_ in NUTRIENTS)

    vis_q = visible_kcal.quantize(D('1'))
    hid_lo_q, hid_hi_q = _bounds(hidden_low, hidden_high)
    hid_mid_q = ((hidden_low + hidden_high) / 2).quantize(D('1'))
    recipe = {
        'sugar_g': (hidden_sug_low, hidden_sug_high),
        'sat_fat_g': (hidden_sat_low, hidden_sat_high),
        'sodium_mg': (hidden_sod_low, hidden_sod_high),
    }
    nutrients = {}
    for nut_key, _, _, step in NUTRIENTS:
        low, high = recipe.get(nut_key, (D(0), D(0)))
        nutrients[nut_key] = {
            'visible': _q(micros[nut_key], step),
            'hidden': _q((low + high) / 2, step),
            'hidden_low': _q(low, step),
            'hidden_high': _q(high, step),
            'partial': nut_key in partial,
        }

    positive_known = [(key, g) for key, g in known if g > 0]
    compat_nutrition = food_nutrition(positive_known, method_key, whole=whole) if positive_known else None
    known_share = (total_known / total_all).quantize(D('0.01')) if total_all > 0 else D('1.00')
    return {
        'grams': total_all.quantize(D('1')),
        'kcal': {'low': vis_q, 'mid': vis_q, 'high': vis_q},
        'hidden_kcal': {'low': hid_lo_q, 'mid': hid_mid_q, 'high': hid_hi_q},
        'macros': {
            'protein': protein.quantize(D('0.1')),
            'carb': (carb + hidden_sugar).quantize(D('0.1')),
            'fat': (fat + hidden_fat).quantize(D('0.1')),
        },
        'nutrients': nutrients,
        'nutrition': compat_nutrition,
        'known_share': known_share,
    }


# Layered bowl physics & general Recipe Prior Fusion:
# In top-down food photos, translucent/absorbed liquids (thickened gravy, curry sauce, donburi sauce, soup broth) and
# bottom-layer steamed staples are systematically occluded by surface toppings. RECIPE_PRIORS defines general
# dish-family weight-share priors (typical_share, [min_share, max_share], prior_weight by visual observability):
#   - absorbed_liquid / broth (low visual observability): prior-dominant Bayesian fusion (w_prior = 0.65-0.75)
#   - occluded_base (steamed rice/noodles underneath): balanced fusion (w_prior = 0.40-0.45)
#   - surface_solid (visible meat/egg/vegetables): vision-dominant with gentle shrinkage (w_prior = 0.30-0.35)
# Single-ingredient dishes, drinks, and non-staple side dishes are never modified.
LAYER_THICKNESS_CM = 1.0
LAYER_COVERAGE_SHARE = 0.75
INNER_RIM_AREA_RATIO = 0.78  # inner opening area vs outer rim circle on typical bowls
TOPPING_SHARE_BOUNDS = (0.18, 0.42)
DEFAULT_LAYERED_TOPPING_CAP = 0.28

# family -> {role: (typical_share, min_share, max_share, prior_weight, default_key_or_None)}
RECIPE_PRIORS = {
    'gravy_rice_bowl': {  # 燴飯 / 滑蛋蓋飯 / 勾芡蓋飯: water-based starch gravy ~25-35%, steamed staple ~42-58%, toppings ~15-30%
        'base': (0.50, 0.38, 0.60, 0.45, None),
        'sauce': (0.28, 0.20, 0.38, 0.75, 'gravy_sauce'),
        'topping': (0.22, 0.14, 0.34, 0.30, None),
    },
    'curry_rice': {  # 咖哩飯: steamed rice ~42-60%, curry sauce ~22-40%, solid meat/veg ~12-30%
        'base': (0.50, 0.38, 0.62, 0.40, None),
        'sauce': (0.30, 0.20, 0.42, 0.70, 'curry_sauce'),
        'topping': (0.20, 0.10, 0.34, 0.30, None),
    },
    'donburi_rice_bowl': {  # 丼飯 / 蓋飯 / 滷肉飯 / 雞肉飯 (layered rice bowl without heavy gravy)
        'base': (0.74, 0.60, 0.85, 0.45, None),
        'sauce': (0.08, 0.04, 0.18, 0.60, None),
        'topping': (0.24, 0.12, 0.35, 0.35, None),
    },
    'stir_fried_staple': {  # 炒飯 / 炒麵 / 炒米粉 / 炒粄條 / 義大利麵 (mixed solids: trust vision inside [0.55, 0.90])
        'base': (0.72, 0.55, 0.90, 0.45, None),
        'topping': (0.28, 0.10, 0.45, 0.45, None),
    },
    'soup_noodle_or_soup': {  # 湯麵 / 牛肉麵 / 羹湯 / 湯品: broth dominates bowl weight (~40-65%)
        'sauce': (0.52, 0.38, 0.68, 0.70, 'clear_broth'),
        'base': (0.32, 0.20, 0.45, 0.40, None),
        'topping': (0.16, 0.08, 0.30, 0.30, None),
    },
}

# Maps known FOOD_TEMPLATES composite keys to their general dish family (leaves single-ingredient templates untouched).
TEMPLATE_RECIPE_FAMILY = {
    'beef_noodles': 'soup_noodle_or_soup',
    'chicken_mushroom_soup': 'soup_noodle_or_soup',
    'fried-spanish_mackerel_thick_soup': 'soup_noodle_or_soup',
    'braised_pork_over_rice': 'donburi_rice_bowl',
    'turkey_rice': 'donburi_rice_bowl',
    'fried_instant_noodles': 'stir_fried_staple',
    'fried_rice_noodles': 'stir_fried_staple',
}


def component_layer(key, declared=None):
    """'base', 'sauce', 'topping' or 'condiment' for one component inside a composite dish."""
    if key in CONDIMENT_KEYS:
        return 'condiment'  # also when Gemini calls it a sauce
    if declared in ('base', 'sauce', 'topping'):
        return declared
    if key in BASE_STAPLE_KEYS:
        return 'base'
    if key in SAUCE_LIQUID_KEYS:
        return 'sauce'
    return 'topping'


def infer_dish_family(components, method='none', container='plate', *, class_name=None, bowl_structure=None):
    """General composite dish family key in RECIPE_PRIORS, or None for single-ingredient / side / drink items."""
    if container == 'cup' or str(method or '').startswith('drink_') or method == 'sweet_soup':
        return None
    keys = [k for k, s in (components or []) if k in INGREDIENTS and s > 0]
    if not keys:
        return None
    key_set = set(keys)
    has_staple = bool(key_set & BASE_STAPLE_KEYS)
    has_non_staple = bool(key_set - BASE_STAPLE_KEYS)

    # Single-ingredient items are untouched unless explicitly a thickened_gravy/soup staple bowl missing its liquid.
    if len(key_set) <= 1 and not (has_staple and method == 'thickened_gravy'):
        return None

    if has_staple and ('curry_sauce' in key_set or 'coconut_milk' in key_set):
        return 'curry_rice'
    if has_staple and (method == 'thickened_gravy' or 'gravy_sauce' in key_set):
        return 'gravy_rice_bowl'
    if container == 'bowl' and (method == 'soup' or 'clear_broth' in key_set or 'thick_soup' in key_set):
        return 'soup_noodle_or_soup'
    if method == 'stir_fried' and has_staple and has_non_staple:
        return 'stir_fried_staple'
    if container == 'bowl' and bowl_structure == 'layered' and has_staple and has_non_staple:
        return 'donburi_rice_bowl'
    if class_name in TEMPLATE_RECIPE_FAMILY and len(key_set) >= 2:
        return TEMPLATE_RECIPE_FAMILY[class_name]
    return None


def _project_role_shares(raw_shares, bounds):
    """Project role weights onto simplex (sum = 1.0) while respecting each role's [min_s, max_s] bounds."""
    vals = {r: min(bounds[r][1], max(bounds[r][0], v)) for r, v in raw_shares.items()}
    for _ in range(6):
        diff = 1.0 - sum(vals.values())
        if abs(diff) < 1e-6:
            break
        if diff > 0:
            free = [r for r in vals if vals[r] < bounds[r][1] - 1e-6]
            room = {r: bounds[r][1] - vals[r] for r in free}
        else:
            free = [r for r in vals if vals[r] > bounds[r][0] + 1e-6]
            room = {r: vals[r] - bounds[r][0] for r in free}
        tot_room = sum(room.values())
        if tot_room <= 1e-9:
            break
        for r in free:
            step = diff * (room[r] / tot_room)
            vals[r] = min(bounds[r][1], max(bounds[r][0], vals[r] + step))
    s_all = sum(vals.values())
    return {r: v / s_all for r, v in vals.items()} if s_all > 0 else vals


def fuse_recipe_prior(components, method='none', *, container='plate', class_name=None, bowl_structure=None,
                      rim_cm=None, volume_ml=None, layers=None):
    """Visibility-weighted Bayesian fusion of visual component shares with general dish-family recipe priors.

    - Absorbed/liquid roles (gravy, curry, broth) use prior-dominant fusion with lower-bound protection so top-down
      occlusion never collapses gravy/broth to 0-5%.
    - Surface solid toppings retain high visual weight with gentle shrinkage and preserve relative visual ratios
      among individual toppings.
    - Plain single-ingredient dishes, drinks, and non-staple sides pass through unchanged.
    """
    parsed = []
    for entry in components or []:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            continue
        key, raw_share = entry
        share = _positive_share(raw_share)
        if share is not None:
            parsed.append((key, share))
    if not parsed:
        return []

    family = infer_dish_family(parsed, method, container, class_name=class_name, bowl_structure=bowl_structure)
    if family is None:
        return parsed

    layer_map = layers or {}
    spec = RECIPE_PRIORS[family]
    tagged = [(k, s, component_layer(k, layer_map.get(k))) for k, s in parsed if k in INGREDIENTS]
    known = [entry for entry in tagged if entry[2] in spec]
    # What the family has no prior for (a condiment, the tomato sauce of a stir-fried pasta) keeps the share seen.
    unmodelled = [(k, s) for k, s, role in tagged if role not in spec]
    unknown = [(k, s) for k, s in parsed if k not in INGREDIENTS]
    tot_known = sum((s for _, s, _ in known), D(0))
    if tot_known <= 0:
        return parsed

    by_role = {'base': [], 'sauce': [], 'topping': []}
    for k, s, role in known:
        by_role[role].append((k, float(s / tot_known)))

    # Inject mandatory missing liquid role (e.g., gravy_sauce on thickened_gravy dish with 0% reported sauce).
    injected_sauce = None
    if 'sauce' in spec and not by_role['sauce'] and spec['sauce'][4] is not None:
        injected_sauce = spec['sauce'][4]
        by_role['sauce'].append((injected_sauce, 0.0))

    active_roles = [r for r in ('base', 'sauce', 'topping') if r in spec and by_role[r]]
    if len(active_roles) < 2:
        return parsed

    # Normalize active family typical priors to sum to 1.0 (handles e.g. broth+meat soup without noodles).
    prior_sum = sum(spec[r][0] for r in active_roles)
    vis_role = {r: sum(v for _, v in by_role[r]) for r in active_roles}

    # Mixed dry stir-fries have no occluded liquid layer: trust vision whenever staple share is already plausible.
    if family == 'stir_fried_staple' and 'base' in vis_role:
        b_lo, b_hi = spec['base'][1], spec['base'][2]
        if b_lo <= vis_role['base'] <= b_hi:
            return parsed

    # A soup without noodles or rice holds anything from 5% solids (蛋花湯) to 50% (湯餃): no typical share fits, and
    # every one of them became 69% broth. What was seen stays, unless a soup's broth was left out or is far too small.
    if family == 'soup_noodle_or_soup' and not any(k in BASE_STAPLE_KEYS for k, _, _ in known):
        if method != 'soup' or vis_role['sauce'] >= spec['sauce'][1]:  # 滷白菜, 關東煮: some broth, but no soup
            return parsed
        broth = spec['sauce'][0] / (spec['sauce'][0] + spec['topping'][0]) if injected_sauce else spec['sauce'][1]
        solids = 1.0 - vis_role['sauce']
        fused_roles = {r: broth if r == 'sauce' else (1.0 - broth) * vis_role[r] / solids for r in active_roles}
    # On a flat plate, solid ingredients lie spread out visibly (no deep-bowl vertical occlusion): fuse only the
    # absorbed/liquid sauce role and preserve visible solids' relative proportions.
    elif container != 'bowl' and 'sauce' in active_roles:
        typ, lo, hi, w_p, _ = spec['sauce']
        p_norm = typ / prior_sum
        sauce_fused = min(hi, max(lo, (1.0 - w_p) * vis_role['sauce'] + w_p * p_norm))
        non_sauce_roles = [r for r in active_roles if r != 'sauce']
        non_sauce_vis = sum(vis_role[r] for r in non_sauce_roles)
        rem = max(0.0, 1.0 - sauce_fused)
        fused_roles = {'sauce': sauce_fused}
        for r in non_sauce_roles:
            fused_roles[r] = rem * (vis_role[r] / non_sauce_vis) if non_sauce_vis > 0 else rem / len(non_sauce_roles)
    else:
        raw_fused = {}
        bounds = {}
        for r in active_roles:
            typ, lo, hi, w_p, _ = spec[r]
            p_norm = typ / prior_sum
            if r == 'topping' and container == 'bowl' and bowl_structure == 'layered':
                if rim_cm and volume_ml:
                    import math
                    inner_area = INNER_RIM_AREA_RATIO * math.pi * (float(rim_cm) / 2.0) ** 2
                    layer_cap = min(TOPPING_SHARE_BOUNDS[1], max(
                        TOPPING_SHARE_BOUNDS[0],
                        inner_area * LAYER_COVERAGE_SHARE * LAYER_THICKNESS_CM / float(volume_ml),
                    ))
                else:
                    layer_cap = DEFAULT_LAYERED_TOPPING_CAP
                hi = min(hi, layer_cap)
                lo = min(lo, hi)
            raw_fused[r] = (1.0 - w_p) * vis_role[r] + w_p * p_norm
            bounds[r] = (lo, hi)
        fused_roles = _project_role_shares(raw_fused, bounds)
    # Preserve total scale of known shares (usually 100) while scaling each component within its role.
    out_map = {}
    order = []
    for r in active_roles:
        target_pct = fused_roles[r] * float(tot_known)
        items_r = by_role[r]
        vis_r = sum(v for _, v in items_r)
        for k, v in items_r:
            share_pct = target_pct * (v / vis_r) if vis_r > 0 else target_pct / len(items_r)
            if k not in out_map:
                order.append(k)
                out_map[k] = 0.0
            out_map[k] += share_pct

    result = [(k, D(str(round(out_map[k], 1))).quantize(D('0.1'), rounding=ROUND_HALF_UP))
              for k in order if out_map[k] > 0]
    return result + unmodelled + unknown


def rebalance_layered_bowl_components(components, *, rim_cm=None, volume_ml=None, layers=None):
    """Cap combined solid-topping share of a layered rice/noodle bowl to one physical surface layer (~1 cm thick).

    components: [(ingredient_key, share), ...]. layers: optional {ingredient_key: 'base'|'sauce'|'topping'}.
    Preserves relative ratios among toppings and among base+sauce; leaves already-reasonable shares untouched.
    """
    parsed = []
    for entry in components or []:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            continue
        key, raw_share = entry
        share = _positive_share(raw_share)
        if share is not None:
            parsed.append((key, share))
    if not parsed:
        return []
    layer_map = layers or {}
    tagged = [(key, share, component_layer(key, layer_map.get(key))) for key, share, in parsed]
    total = sum((s for _, s, _ in tagged), D(0))
    if total <= 0:
        return [(k, s) for k, s, _ in tagged]
    base_sum = sum((s for _, s, role in tagged if role == 'base'), D(0))
    under_sum = sum((s for _, s, role in tagged if role != 'topping'), D(0))
    topping_sum = sum((s for _, s, role in tagged if role == 'topping'), D(0))
    if base_sum <= 0 or topping_sum <= 0:
        return [(k, s) for k, s, _ in tagged]

    if rim_cm is not None and volume_ml is not None and float(rim_cm) > 0 and float(volume_ml) > 0:
        import math
        inner_area = INNER_RIM_AREA_RATIO * math.pi * (float(rim_cm) / 2) ** 2
        layer_ml = inner_area * LAYER_COVERAGE_SHARE * LAYER_THICKNESS_CM
        cap_frac = min(TOPPING_SHARE_BOUNDS[1], max(TOPPING_SHARE_BOUNDS[0], layer_ml / float(volume_ml)))
    else:
        cap_frac = DEFAULT_LAYERED_TOPPING_CAP

    cap = D(str(round(cap_frac, 4))) * total
    if topping_sum <= cap:
        return [(k, s) for k, s, _ in tagged]

    top_scale = cap / topping_sum
    under_scale = (total - cap) / under_sum
    rebalanced = []
    for key, share, role in tagged:
        scaled = share * (top_scale if role == 'topping' else under_scale)
        rebalanced.append((key, scaled.quantize(D('0.1'), rounding=ROUND_HALF_UP)))
    return rebalanced
