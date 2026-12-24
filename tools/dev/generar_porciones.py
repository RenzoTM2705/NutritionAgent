"""Genera app/estimation/porciones.json desde los archivos públicos de USDA.

    python tools/dev/generar_porciones.py <carpeta con sr.zip y fn.zip>

Los archivos (dominio público) se bajan a mano de
https://fdc.nal.usda.gov/download-datasets y no se guardan en el repositorio:

- sr.zip: FoodData_Central_sr_legacy_food_json_2018-04.zip
- fn.zip: FoodData_Central_survey_food_json_2024-10-31.zip (FNDDS 2021-2023)

Los valores por 100 g y los gramos de cada medida son de USDA. Es criterio de
esta app, y así se le dice al usuario, cuántas medidas lleva una porción
corriente (``porcion``: mínimo, habitual y máximo).
"""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

DESTINO = Path(__file__).resolve().parents[2] / "app" / "estimation" / "porciones.json"

NUTRIENTES = {
    1008: "kcal", 1003: "proteina_g", 1004: "grasa_g", 1005: "carbo_g",
    1093: "sodio_mg", 1092: "potasio_mg", 1091: "fosforo_mg", 1079: "fibra_g",
    2000: "azucares_g", 1063: "azucares_g", 1258: "grasa_saturada_g",
}

# id de FDC | nombre | otros nombres | estado | porción | medidas
#   porción: medida mínimo,habitual,máximo
#   medidas: nombre=medida de USDA; con «/» son tamaño pequeño/mediano/grande
TABLA = """
2708408|Arroz blanco cocido|arroz;arroz blanco;arroz graneado;arroz sancochado|cocido|taza 0.5,1,2|taza=1 cup, cooked
168877|Arroz blanco crudo|arroz;arroz crudo|crudo|taza 0.25,0.4,0.75|taza=1.0 cup
2708414|Arroz integral cocido|arroz integral|cocido|taza 0.5,1,2|taza=1 cup, cooked
2708952|Arroz chaufa (arroz frito)|arroz chaufa;chaufa;arroz frito|cocido|taza 1,1.5,2.5|taza=1 cup
2708400|Quinua cocida|quinua;quinoa|cocido|taza 0.5,0.75,1.5|taza=1 cup, cooked
168874|Quinua cruda|quinua;quinoa|crudo|taza 0.25,0.35,0.5|taza=1.0 cup
2708357|Fideos cocidos|fideos;tallarines;pasta;espagueti;spaghetti;tallarin;macarrones;laminas de lasana;fideos de lasana;pasta de lasana|cocido|taza 0.75,1.25,2.5|taza=1 cup, cooked
169736|Fideos crudos|fideos;tallarines;pasta;espagueti|crudo|taza 0.75,1,1.5|taza=1.0 cup spaghetti
2708381|Avena cocida en agua|avena;avena cocida|cocido|taza 0.75,1,1.5|taza=1 cup, cooked
172989|Avena cruda en hojuelas|avena;avena cruda;hojuelas de avena|crudo|taza 0.33,0.5,1|taza=0.5 cup*2
2705956|Pechuga de pollo cocida sin piel|pechuga;pechuga de pollo;pollo a la plancha;pollo desmenuzado|cocido|unidad 0.6,1,1.5|unidad=1 small breast/1 medium breast/1 large breast;taza=1 cup, cooked, diced;tajada=1 medium slice
2706038|Muslo de pollo guisado sin piel|muslo;muslo de pollo;encuentro;pollo guisado;entrepierna|cocido|unidad 1,1.5,3|unidad=1 small thigh/1 medium thigh/1 large thigh;taza=1 cup, cooked, diced
2705933|Pollo asado con piel|pollo;presa de pollo;pollo cocido;pollo al horno;pollo a la brasa;pollo a la olla;pollo sancochado|cocido|taza 0.5,1,1.75|presa=1 piece;taza=1 cup, cooked, diced;tajada=1 slice
2705975|Pechuga de pollo frita rebozada|pollo frito;pollo broaster;milanesa de pollo;pollo empanizado|cocido|unidad 0.5,1,1.5|unidad=1 small breast/1 medium breast/1 large breast;taza=1 cup, cooked, diced
171077|Pechuga de pollo cruda|pechuga;pechuga de pollo|crudo|unidad 0.4,0.6,1|unidad=1.0 piece
2705832|Bistec de res cocido|bistec;bistec de res;bife;churrasco;lomo;lomo de res;carne;carne de res;res;lomo fino|cocido|unidad 0.5,0.75,1.5|unidad=1 thin/1 regular/1 thick;taza=1 cup;trozo=1 piece/slice, any size
168728|Carne de res cruda|carne;carne de res;res;lomo;lomo de res;lomo fino;bistec;bistec de res;bife;churrasco|crudo|libra 0.25,0.4,0.6|libra=1.0 lb
2705849|Carne de res guisada|carne guisada;carne de guiso;asado de res;estofado de res;seco de res|cocido|taza 0.5,1,1.5|taza=1 cup
2705854|Carne molida cocida|carne molida;carne picada|cocido|taza 0.35,0.65,1.25|taza=1 cup
174036|Carne molida cruda|carne molida;carne picada|crudo|gramos 80,120,200|
2705866|Chuleta de cerdo cocida|chuleta;chuleta de cerdo;cerdo;chancho;carne de cerdo;lomo de cerdo|cocido|unidad 0.65,1,1.75|unidad=1 thin/1 regular/1 thick;taza=1 cup
2706109|Pavo cocido sin piel|pavo;pechuga de pavo;pavita|cocido|taza 0.35,0.65,1.25|taza=1 cup
2706323|Tilapia al vapor|tilapia;pescado al vapor;pescado sancochado|cocido|unidad 0.75,1.25,2|unidad=1 small/regular fillet//1 large fillet;taza=1 cup
2706295|Pescado blanco al horno|pescado;pescado cocido;filete de pescado;pescado al horno;pescado a la plancha;corvina;merluza;lenguado|cocido|unidad 0.75,1.25,2|unidad=1 small/regular fillet//1 large fillet;taza=1 cup
2706298|Pescado frito rebozado|pescado frito;chicharron de pescado|cocido|unidad 0.75,1.25,2|unidad=1 small/regular fillet//1 large fillet;taza=1 cup
175176|Tilapia cruda|pescado;tilapia;filete de pescado|crudo|unidad 0.75,1.25,2|unidad=1.0 fillet
2706285|Salmón cocido|salmon|cocido|unidad 0.6,1,1.5|unidad=1 small/regular fillet//1 large fillet;taza=1 cup
2706311|Atún en conserva|atun;atun en lata;atun en agua|listo|taza 0.35,0.65,1|taza=1 cup
2706363|Camarones o langostinos cocidos|camarones;camaron;langostinos;langostino|cocido|taza 0.35,0.65,1.25|unidad=1 small/medium shrimp//1 large/jumbo shrimp;taza=1 cup
2706333|Calamar cocido|calamar;calamares|cocido|taza 0.35,0.65,1.25|taza=1 cup
2706463|Ceviche|ceviche;cebiche|listo|taza 0.75,1.25,2|taza=1 cup
2707154|Huevo sancochado|huevo;huevo duro;huevo sancochado;huevo cocido;huevo hervido;huevo pasado|cocido|unidad 1,1,2|unidad=1 egg
2707158|Huevo frito|huevo frito;huevo a la inglesa|cocido|unidad 1,1,2|unidad=1 egg
2707200|Huevos revueltos con aceite|huevo revuelto;huevos revueltos;tortilla de huevo;omelette;omelet|cocido|unidad 1,2,3|unidad=1 egg;taza=1 cup
171287|Huevo crudo|huevo|crudo|unidad 1,1,2|unidad=1.0 medium/1.0 large/1.0 extra large
2709388|Papa sancochada|papa amarilla;papa blanca;papa;papas;patata;papa sancochada;papa cocida;papa hervida|cocido|unidad 0.5,1,2|unidad=1 small/1 medium/1 large;taza=1 cup
2709456|Papas fritas|papas fritas;papa frita;patatas fritas|cocido|taza 1,1.75,3|taza=1 cup;unidad=1 fry, NS as to shape
2709492|Puré de papa|pure;pure de papa;pure de papas|cocido|taza 0.5,0.75,1.25|taza=1 cup
170026|Papa cruda|papa amarilla;papa blanca;papa huayro;papa;papas;patata|crudo|unidad 0.5,1,2|unidad=1.0 Potato small/1.0 Potato medium/1.0 Potato large
2709702|Camote sancochado|camote;batata;camote sancochado;boniato|cocido|unidad 0.35,0.75,1.25|unidad=1 small/1 medium/1 large
2709564|Yuca cocida|yuca;mandioca|cocido|taza 0.35,0.75,1.25|taza=1 cup
2709558|Plátano de freír cocido|platano sancochado;platano verde|cocido|unidad 0.35,0.5,1|unidad=1 whole;taza=1 cup;tajada=1 slice
2709559|Plátano frito|platano frito;maduro frito;tajadas de platano|cocido|unidad 0.35,0.5,1|unidad=1 whole;taza=1 cup;tajada=1 slice
2709910|Choclo cocido|choclo;maiz;elote;choclo sancochado|cocido|unidad 0.5,1,1.5|unidad=1 regular ear;taza=1 cup
2707359|Frejoles negros guisados|frejol negro;frejoles negros;frijoles negros|cocido|taza 0.5,0.9,1.5|taza=1 cup
2707379|Frejoles guisados|frejol;frejoles;frijol;frijoles;menestra;menestras;frejol canario;porotos;habichuelas|cocido|taza 0.5,0.9,1.5|taza=1 cup
173734|Frejoles crudos|frejol;frejoles;frijoles;menestra|crudo|taza 0.25,0.35,0.5|taza=1.0 cup
2707424|Lentejas guisadas|lenteja;lentejas;lentejitas|cocido|taza 0.5,0.9,1.5|taza=1 cup
172420|Lentejas crudas|lenteja;lentejas|crudo|taza 0.25,0.35,0.5|taza=1.0 cup
2707414|Garbanzos guisados|garbanzo;garbanzos|cocido|taza 0.5,0.9,1.5|taza=1 cup
2707368|Pallares guisados|pallar;pallares|cocido|taza 0.5,0.9,1.5|taza=1 cup
2707367|Habas cocidas|haba;habas|cocido|taza 0.25,0.5,1|taza=1 cup
2709959|Arvejas cocidas|arveja;arvejas;alverjas;guisantes;chicharos|cocido|taza 0.1,0.25,0.75|taza=1 cup
2709822|Ensalada de lechuga y tomate sin aliño|ensalada;ensalada fresca;ensalada mixta;ensalada verde;ensalada de lechuga y tomate|crudo|taza 0.75,1.5,2.5|taza=1 cup
2709789|Lechuga|lechuga|crudo|taza 0.5,1,2|taza=1 cup;hoja=1 leaf
2709719|Tomate|tomate;tomates;jitomate|crudo|unidad 0.35,0.6,1.25|unidad=1 whole;taza=1 cup;tajada=1 slice
2709721|Tomate cocido|tomate|cocido|unidad 0.25,0.5,1|unidad=1 whole;taza=1 cup
2709795|Cebolla|cebolla;cebolla roja;cebolla blanca;cebolla colorada;cebolla morada;cebolla cabezona;cebollas;salsa criolla;sarsa criolla|crudo|taza 0.1,0.25,0.6|unidad=1 whole;taza=1 cup;tajada=1 slice
2709794|Cebolla china|cebolla china;cebollita china;cebolleta;cebolla de verdeo|crudo|unidad 0.5,1,3|unidad=1 whole;taza=1 cup
2709660|Zanahoria cruda|zanahoria;zanahorias;zanahoria rallada|crudo|taza 0.2,0.4,0.8|unidad=1 regular carrot;taza=1 cup
2709664|Zanahoria cocida|zanahoria;zanahorias|cocido|taza 0.2,0.4,0.8|unidad=1 regular carrot;taza=1 cup
2709784|Pepino|pepino;pepinillo|crudo|taza 0.25,0.5,1|taza=1 cup;tajada=1 piece/slice;unidad=1 regular
2709645|Brócoli cocido|brocoli|cocido|taza 0.35,0.75,1.5|taza=1 cup
2710013|Verduras mixtas cocidas|verduras;verduras mixtas;verduras salteadas;vegetales;verduras cocidas|cocido|taza 0.25,0.5,1|taza=1 cup
2709615|Espinaca cocida|espinaca;espinacas;acelga|cocido|taza 0.25,0.5,1|taza=1 cup
2709773|Col cruda|col;repollo|crudo|taza 0.5,1,2|taza=1 cup
2709694|Zapallo cocido|zapallo;calabaza;auyama|cocido|taza 0.25,0.5,1|taza=1 cup
2709852|Vainitas cocidas|vainita;vainitas;judias verdes;ejotes|cocido|taza 0.25,0.5,1|taza=1 cup
2709872|Beterraga cocida|beterraga;betarraga;remolacha|cocido|taza 0.25,0.5,1|taza=1 cup
2709937|Champiñones cocidos|champinon;champinones;hongos;setas|cocido|taza 0.25,0.5,1|taza=1 cup
2709801|Pimiento rojo|pimiento;pimenton;morron|crudo|taza 0.1,0.25,0.5|taza=1 cup
2709798|Ají|aji;aji amarillo;aji limo;rocoto;chile|crudo|unidad 0.25,0.5,1|unidad=1 whole
2709786|Ajo|ajo;ajos;diente de ajo|crudo|diente 0.5,1,3|diente=1 clove
2709778|Apio|apio|crudo|taza 0.1,0.25,0.5|taza=1 cup
2709782|Culantro|culantro;cilantro|crudo|taza 0.05,0.1,0.25|taza=1 cup
2709223|Palta|palta;aguacate;avocado|crudo|unidad 0.25,0.5,1|unidad=1 fruit;taza=1 cup;tajada=1 slice
2709224|Plátano de seda|platano;banana;platano de seda;guineo;banano|crudo|unidad 0.8,1,1.3|unidad=1 banana;taza=1 cup
2709215|Manzana|manzana|crudo|unidad 0.75,1,1.25|unidad=1 small/1 medium/1 large;taza=1 cup
2709171|Naranja|naranja|crudo|unidad 0.75,1,1.5|unidad=1 fruit;taza=1 cup
2709175|Mandarina|mandarina|crudo|unidad 1,1,2|unidad=1 fruit;taza=1 cup
2709246|Papaya|papaya|crudo|taza 0.75,1.25,2|taza=1 cup
2709242|Mango|mango|crudo|taza 0.75,1.25,2|unidad=1 mango;taza=1 cup
2709260|Piña|pina|crudo|taza 0.5,1,1.75|taza=1 cup;tajada=1 slice
2709270|Sandía|sandia|crudo|taza 1,1.75,3|taza=1 cup
2709237|Uvas|uva;uvas|crudo|taza 0.5,1,1.5|taza=1 cup;unidad=1 grape
2709283|Fresas|fresa;fresas;frutilla|crudo|taza 0.5,1,1.5|taza=1 cup
2709254|Pera|pera|crudo|unidad 0.75,1,1.25|unidad=1 fruit;taza=1 cup
2709249|Durazno|durazno;melocoton|crudo|unidad 0.75,1,1.5|unidad=1 fruit;taza=1 cup
2709248|Maracuyá|maracuya;granadilla|crudo|unidad 1,2,3|unidad=1 fruit
2709212|Pasas|pasas;pasa|listo|taza 0.05,0.1,0.25|taza=1 cup
2709184|Jugo de limón|limon;jugo de limon;zumo de limon|crudo|unidad 0.25,0.5,1.5|unidad=Juice of 1 lime;taza=1 fl oz (no ice)*8
2707655|Pan blanco de corteza dura|pan;pan frances;pan baguette;pan de yema;marraqueta|listo|unidad 0.5,1,2|unidad=1 medium/regular/sandwich size roll
2707598|Pan de molde blanco|pan de molde;pan blanco;tostada;pan tajado|listo|tajada 1,2,3|tajada=1 medium or regular slice;unidad=1 medium or regular slice
2707709|Pan de molde integral|pan integral|listo|tajada 1,2,3|tajada=1 medium or regular slice;unidad=1 medium or regular slice
2708167|Galletas saladas|galleta salada;galletas saladas;galleta de soda;galletas de soda|listo|unidad 4,6,10|unidad=1 cracker
2707899|Galletas dulces|galleta;galletas;galleta dulce|listo|unidad 1,2,4|unidad=1 small/1 medium/1 large
2705385|Leche entera|leche;leche entera;leche fresca|listo|taza 0.75,1,1.5|taza=1 cup
2705388|Leche descremada|leche descremada;leche light;leche sin grasa|listo|taza 0.75,1,1.5|taza=1 cup
2705399|Leche evaporada|leche evaporada;leche de tarro|listo|taza 0.06,0.25,0.5|taza=1 cup
2705418|Yogur natural entero|yogur;yogurt;yogur natural;yogurt natural|listo|taza 0.5,0.75,1.25|taza=1 cup
2705745|Queso fresco|queso;queso fresco|listo|tajada 1,1.5,3|tajada=1 slice;taza=1 cup
2705722|Queso mozzarella|mozzarella;queso mozzarella;queso derretido|listo|tajada 1,1.5,3|tajada=1 slice;taza=1 cup, shredded
2705709|Queso cheddar|cheddar;queso cheddar|listo|tajada 1,1.5,3|tajada=1 slice;taza=1 cup, shredded
2705717|Queso edam o gouda|queso edam;edam;queso gouda;gouda;queso mantecoso|listo|tajada 1,1.5,3|tajada=1 slice;taza=1 cup, diced
2705728|Queso parmesano rallado|queso parmesano;parmesano;queso rallado|listo|cucharada 0.5,1,3|cucharada=1 tablespoon
2705597|Crema de leche|crema de leche;crema;nata|listo|taza 0.06,0.12,0.25|taza=1 cup
2710154|Mantequilla|mantequilla|listo|cucharada 0.35,0.7,1.5|cucharada=1 tablespoon
2710180|Aceite vegetal|aceite;aceite vegetal;aceite de girasol;aceite de soya|listo|cucharada 0.5,1,2|cucharada=1 tablespoon
2710186|Aceite de oliva|aceite de oliva;oliva|listo|cucharada 0.5,1,2|cucharada=1 tablespoon
2710204|Mayonesa|mayonesa|listo|cucharada 0.5,1,2.5|cucharada=1 tablespoon
2709733|Kétchup|ketchup;catsup;salsa de tomate dulce|listo|cucharada 0.5,1,2|cucharada=1 tablespoon
2710085|Mostaza|mostaza|listo|cucharada 0.35,0.7,1.5|cucharada=1 tablespoon
2707442|Salsa de soya|sillao;salsa china;salsa de soya;salsa de soja;soya|listo|cucharada 0.5,1,2|cucharada=1 tablespoon
2709351|Vinagre|vinagre;vinagre blanco;vinagre de manzana;vinagre de arroz|listo|cucharada 0.5,1,2|cucharada=1 tablespoon
2710090|Aceitunas negras|aceituna;aceitunas|listo|unidad 1,2,6|unidad=1 olive
2710258|Azúcar|azucar;azucar blanca;azucar rubia|listo|cucharadita 1,2,4|cucharadita=1 teaspoon;taza=1 cup
2710281|Miel|miel;miel de abeja|listo|cucharada 0.33,0.67,1.5|cucharada=1 tablespoon
2710301|Mermelada|mermelada|listo|cucharada 0.5,1,2|cucharada=1 tablespoon
2707537|Mantequilla de maní|mantequilla de mani;crema de mani|listo|cucharada 0.5,1.5,3|cucharada=1 tablespoon
2707515|Maní tostado con sal|mani;cacahuate;cacahuetes|listo|taza 0.1,0.2,0.4|taza=1 cup, NFS
2707489|Almendras|almendra;almendras|listo|taza 0.1,0.2,0.4|taza=1 cup;unidad=1 nut
2709422|Papas fritas de bolsa|chips;papas de bolsa;papitas|listo|taza 0.75,1.25,2.5|taza=1 cup
2705878|Jamón|jamon;jamonada|listo|tajada 0.35,0.75,1.5|tajada=1 regular/thin slice
2706410|Salchichas en salsa de tomate|salchichas en salsa|cocido|taza 0.35,0.65,1.25|taza=1 cup
2706179|Chorizo|chorizo|cocido|unidad 0.5,1,2|unidad=1 bun-size or griller link
2706190|Salchicha cocida|salchicha;hot dog;salchichas|cocido|unidad 0.5,1,2|unidad=1 bun-size or griller link
2706153|Hígado de res cocido|higado;higado de res;higado frito|cocido|taza 0.5,0.85,1.25|taza=1 cup
2706154|Hígado de pollo cocido|higado de pollo;higaditos|cocido|taza 0.35,0.75,1.25|taza=1 cup
169448|Corazón de res cocido|corazon;corazon de res;anticucho;anticuchos|cocido|gramos 70,120,200|
174769|Mondongo cocido|mondongo;panza;librillo;callos|cocido|gramos 60,100,170|
2705902|Chicharrón de piel de cerdo|piel de cerdo frita|listo|taza 0.25,0.75,1.5|taza=1 cup
2710541|Gaseosa cola|gaseosa;coca cola;cola;refresco;soda|listo|taza 0.75,1.25,2|taza=1 fl oz (no ice)*8;lata=1 can (12 fl oz)
2710616|Cerveza|cerveza;chela|listo|taza 1,1.5,3|taza=1 fl oz*8;lata=1 can or bottle (12 fl oz)
2710688|Vino tinto|vino;vino tinto|listo|copa 0.6,1,2|copa=1 glass;taza=1 fl oz*8
2710375|Café sin azúcar|cafe;cafe pasado;cafe negro;cafe solo|listo|taza 0.75,1,1.5|taza=1 cup
2710502|Infusión sin azúcar|infusion;manzanilla;mate;te;anis|listo|taza 0.75,1,1.5|taza=1 cup
2709187|Jugo de naranja|jugo de naranja;zumo de naranja|listo|taza 0.75,1,1.75|taza=1 fl oz (no ice)*8
2707132|Caldo|caldo;caldo de pollo;caldo de carne;caldo de verduras;caldo de vegetales|listo|taza 0.75,1,1.5|taza=1 cup
2709149|Sopa de pollo con fideos|sopa;sopa de pollo;caldo de gallina;sopa de fideos;dieta de pollo|cocido|taza 1,1.5,2.5|taza=1 cup
2706678|Guiso de pollo con verduras|guiso;guiso de pollo;estofado;estofado de pollo|cocido|taza 0.75,1.25,2|taza=1 cup
2708799|Tallarín saltado|tallarin saltado;fideos saltados|cocido|taza 1,1.5,2.5|taza=1 cup
2708838|Fideos con salsa de tomate y carne|tallarines rojos;espagueti a la bolonesa;fideos con carne;lasana;lasagna|cocido|taza 0.75,1.25,2|taza=1 cup
2706470|Salsa de tomate con carne|salsa bolonesa;salsa de carne|cocido|taza 0.25,0.5,1|taza=1 cup
2709745|Salsa de tomate|salsa de tomate;salsa roja;salsa para pasta|cocido|taza 0.25,0.5,1|taza=1 cup
2706920|Hamburguesa|hamburguesa;hamburguesa con pan|listo|unidad 0.75,1,1.5|unidad=1 hamburger
2706888|Hamburguesa con queso|hamburguesa con queso;cheeseburger|listo|unidad 0.75,1,1.5|unidad=1 cheeseburger
2708614|Pizza de queso|pizza;pizza de queso;pizza americana|listo|tajada 1,2,4|tajada=1 piece, large pizza;unidad=1 personal size pizza
2706965|Sándwich de jamón y queso|sandwich mixto;sandwich de jamon y queso;pan con jamon y queso|listo|unidad 0.75,1,1.5|unidad=1 regular
2708570|Tamal|tamal;tamales;humita|listo|unidad 1,1,2|unidad=1 item, any size
2705630|Helado de vainilla|helado;helado de vainilla|listo|taza 0.5,0.8,1.5|taza=1 cup
2707853|Torta o queque|torta;queque;pastel;keke;bizcocho|listo|taza 0.5,1,1.75|taza=1 cup;tajada=1 piece/slice, any size
2708304|Panqueques|panqueque;panqueques;hotcakes|listo|unidad 1,2,4|unidad=1 small pancake/1 medium pancake/1 large pancake
2710310|Gelatina|gelatina|listo|taza 0.35,0.5,1|taza=1 cup
2710336|Chocolate oscuro|chocolate;chocolate bitter|listo|unidad 1,3,6|unidad=1 piece;barra=1 pouch/regular size
2708216|Popcorn|canchita;popcorn;palomitas;pop corn|listo|taza 1.5,3,6|taza=1 cup, popped
168894|Harina de trigo|harina;harina de trigo;harina sin preparar|crudo|taza 0.06,0.12,0.25|taza=1.0 cup
171052|Pollo crudo sin piel|pollo;carne de pollo;pollo entero|crudo|gramos 80,130,200|
172385|Muslo de pollo crudo con piel|muslo;muslo de pollo;encuentro;pierna de pollo;presa de pollo|crudo|unidad 0.5,1,2|unidad=1.0 thigh with skin;presa=1.0 thigh with skin
168230|Carne de cerdo cruda|cerdo;chancho;carne de cerdo;lomo de cerdo;chuleta;chuleta de cerdo|crudo|unidad 0.65,1,1.75|unidad=1.0 chop
171098|Pechuga de pavo cruda|pavo;pechuga de pavo;pavita|crudo|gramos 60,120,200|
175167|Salmón crudo|salmon|crudo|gramos 80,130,200|
175179|Camarones crudos|camarones;camaron;langostinos;langostino|crudo|gramos 50,90,170|
174223|Calamar crudo|calamar;calamares|crudo|gramos 50,90,170|
171060|Hígado de pollo crudo|higado de pollo;higaditos|crudo|unidad 1,2,4|unidad=1.0 liver
172183|Clara de huevo cruda|clara;clara de huevo|crudo|unidad 1,2,4|unidad=1.0 large;taza=1.0 cup
172184|Yema de huevo cruda|yema;yema de huevo|crudo|unidad 1,1,2|unidad=1.0 large;taza=1.0 cup
168482|Camote crudo|camote;batata;boniato|crudo|unidad 0.5,1,1.5|unidad=1.0 sweetpotato;taza=1.0 cup, cubes
169985|Yuca cruda|yuca;mandioca|crudo|taza 0.35,0.75,1.25|unidad=1.0 root;taza=1.0 cup
168215|Plátano verde crudo|platano verde;platano macho;platano para freir;platano bellaco|crudo|unidad 0.35,0.5,1|unidad=1.0 plantain
169998|Choclo crudo|choclo;maiz;elote;choclo desgranado|crudo|unidad 0.5,1,1.5|unidad=1.0 ear, medium;taza=1.0 cup
173756|Garbanzos crudos|garbanzo;garbanzos|crudo|taza 0.25,0.35,0.5|taza=1.0 cup;cucharada=1.0 tbsp
174252|Pallares crudos|pallar;pallares|crudo|taza 0.25,0.35,0.5|taza=1.0 cup;cucharada=1.0 tbsp
170377|Habas crudas|haba;habas|crudo|taza 0.25,0.5,1|taza=1.0 cup
170419|Arvejas crudas|arveja;arvejas;alverjas;guisantes;chicharos|crudo|taza 0.1,0.25,0.75|taza=1.0 cup
170379|Brócoli crudo|brocoli|crudo|taza 0.35,0.75,1.5|taza=0.5 cup, chopped or diced*2;unidad=1.0 bunch
168462|Espinaca cruda|espinaca;espinacas;acelga|crudo|taza 0.5,1,2|taza=1.0 cup;hoja=1.0 leaf;atado=1.0 bunch
169295|Zapallo crudo|zapallo;calabaza;auyama;zapallo macre;zapallo loche|crudo|taza 0.25,0.5,1|taza=1.0 cup, cubes
169961|Vainitas crudas|vainita;vainitas;judias verdes;ejotes|crudo|taza 0.25,0.5,1|taza=1.0 cup
169145|Beterraga cruda|beterraga;betarraga;remolacha|crudo|unidad 0.5,1,2|unidad=1.0 beet;taza=1.0 cup
169251|Champiñones crudos|champinon;champinones;hongos;setas|crudo|taza 0.25,0.5,1|taza=1.0 cup, pieces;unidad=1.0 medium
169246|Poro crudo|poro;puerro|crudo|unidad 0.25,0.5,1|unidad=1.0 leek;taza=1.0 cup
169231|Jengibre|jengibre;kion;raiz de jengibre|crudo|cucharadita 0.5,1,3|cucharadita=1.0 tsp
170416|Perejil|perejil|crudo|cucharada 0.5,1,3|cucharada=1.0 tbsp;taza=1.0 cup chopped
172232|Albahaca|albahaca|crudo|cucharada 0.5,1,3|cucharada=2.0 tbsp, chopped*0.5;hoja=5.0 leaves*0.2
171275|Leche condensada|leche condensada|listo|taza 0.06,0.12,0.25|taza=1.0 cup
170172|Leche de coco|leche de coco|listo|taza 0.12,0.25,0.5|taza=1.0 cup;cucharada=1.0 tbsp
173418|Queso crema|queso crema|listo|cucharada 1,2,3|cucharada=1.0 tbsp;taza=1.0 cup
170187|Nueces|nuez;nueces;pecana;pecanas|listo|taza 0.1,0.2,0.4|taza=1.0 cup, chopped
170150|Ajonjolí|ajonjoli;sesamo|listo|cucharada 0.5,1,2|cucharada=1.0 tbsp;taza=1.0 cup
174928|Pan rallado|pan rallado;pan molido|listo|taza 0.1,0.25,0.5|taza=1.0 cup
169698|Maicena|maicena;almidon de maiz;fecula de maiz;chuno|listo|taza 0.03,0.06,0.12|taza=1.0 cup
169593|Cacao en polvo sin azúcar|cacao;cacao en polvo;cocoa;cocoa en polvo|listo|cucharada 1,2,3|cucharada=1.0 tbsp;taza=1.0 cup
172803|Polvo de hornear|polvo de hornear;levadura quimica|listo|cucharadita 0.25,0.5,1|cucharadita=1.0 tsp
175043|Levadura seca|levadura;levadura seca|listo|cucharadita 0.25,0.5,1|cucharadita=1.0 tsp;cucharada=1.0 tbsp;sobre=1.0 packet
169599|Gelatina sin sabor en polvo|gelatina sin sabor;colapez|listo|sobre 0.15,0.25,0.5|sobre=1.0 envelope
173471|Extracto de vainilla|vainilla;esencia de vainilla;extracto de vainilla|listo|cucharadita 0.1,0.25,0.5|cucharadita=1.0 tsp;cucharada=1.0 tbsp
2710689|Vino blanco|vino blanco|listo|copa 0.6,1,2|copa=1 glass
173468|Sal|sal;sal de mesa;sal yodada|listo|cucharadita 0.1,0.25,0.5|cucharadita=1.0 tsp;cucharada=1.0 tbsp;taza=1.0 cup;pizca=1.0 dash
170931|Pimienta negra|pimienta;pimienta negra;pimienta molida|listo|cucharadita 0.05,0.1,0.25|cucharadita=1.0 tsp, ground;cucharada=1.0 tbsp, ground;pizca=1.0 dash
170923|Comino|comino;comino molido|listo|cucharadita 0.05,0.1,0.25|cucharadita=1.0 tsp, whole;cucharada=1.0 tbsp, whole
171328|Orégano seco|oregano;oregano seco|listo|cucharadita 0.1,0.25,0.5|cucharadita=1.0 tsp, leaves
171329|Pimentón en polvo|paprika;pimenton en polvo;pimenton dulce|listo|cucharadita 0.1,0.25,0.5|cucharadita=1.0 tsp;cucharada=1.0 tbsp
171320|Canela molida|canela;canela molida;canela en polvo;rama de canela|listo|cucharadita 0.1,0.25,0.5|cucharadita=1.0 tsp;cucharada=1.0 tbsp
172231|Cúrcuma|curcuma;palillo|listo|cucharadita 0.1,0.25,0.5|cucharadita=1.0 tsp;cucharada=1.0 tbsp
173647|Agua|agua;agua hervida;agua tibia;agua fria|listo|taza 0.75,1,1.5|taza=1.0 serving 8 fl oz
173826|Ternera cruda|ternera;lomo de ternera;carne de ternera|crudo|gramos 80,130,200|
168893|Harina integral|harina integral;harina de trigo integral|crudo|taza 0.06,0.12,0.25|taza=1.0 cup
172240|Vinagre de vino tinto|vinagre tinto;vinagre de vino;vinagre de vino tinto|listo|cucharada 0.5,1,2|cucharada=1.0 tbsp;taza=1.0 cup;cucharadita=1.0 tsp
174529|Salsa de ostión|salsa de ostion;salsa de ostras|listo|cucharada 0.5,1,2|cucharada=1.0 tbsp
171304|Yogur griego|yogur griego;yogurt griego|listo|gramos 100,150,200|
170924|Curry en polvo|curry;curry en polvo|listo|cucharadita 0.25,0.5,1|cucharadita=1.0 tsp;cucharada=1.0 tbsp
171321|Clavo de olor molido|clavo;clavo de olor|listo|cucharadita 0.05,0.1,0.25|cucharadita=1.0 tsp
170917|Laurel seco|laurel|listo|cucharadita 0.25,0.5,1|cucharadita=1.0 tsp, crumbled
"""


def leer_zip(ruta: Path) -> list[dict]:
    with zipfile.ZipFile(ruta) as z:
        nombre = next(n for n in z.namelist() if n.endswith(".json"))
        datos = json.loads(z.read(nombre))
    return next(v for v in datos.values() if isinstance(v, list))


def porciones_de(alimento: dict) -> dict[str, float]:
    salida: dict[str, float] = {}
    for p in alimento.get("foodPortions", []):
        etiqueta = p.get("portionDescription") or f"{p.get('amount', '')} {p.get('modifier', '')}"
        salida[" ".join(etiqueta.split())] = p["gramWeight"]
    return salida


def gramos(etiqueta: str, porciones: dict[str, float]) -> float:
    etiqueta, _, factor = etiqueta.partition("*")
    if etiqueta not in porciones:
        candidatas = [k for k in porciones if k.startswith(etiqueta)]
        if len(candidatas) != 1:
            raise KeyError(f"{etiqueta!r} no está en {porciones}")
        etiqueta = candidatas[0]
    return porciones[etiqueta] * float(factor or 1)


def tamanos(texto: str, porciones: dict[str, float]) -> list[float]:
    """[mínimo, habitual, máximo] en gramos; iguales si USDA da un solo tamaño."""
    if texto in porciones or "/" not in texto:
        g = gramos(texto, porciones)
        return [g, g, g]
    if "//" in texto:  # solo dos tamaños, con «/» dentro de la etiqueta
        a, b = (gramos(t, porciones) for t in texto.split("//"))
        return [a, a, b]
    partes = texto.split("/")
    if len(partes) != 3:
        g = gramos(texto, porciones)
        return [g, g, g]
    return [gramos(t, porciones) for t in partes]


def main() -> int:
    carpeta = Path(sys.argv[1])
    usda = {x["fdcId"]: ("SR Legacy", x) for x in leer_zip(carpeta / "sr.zip")}
    usda.update({x["fdcId"]: ("FNDDS", x) for x in leer_zip(carpeta / "fn.zip")})

    alimentos, errores = [], []
    for linea in filter(None, TABLA.splitlines()):
        fdc, nombre, alias, estado, porcion, medidas = linea.split("|")
        try:
            base, x = usda[int(fdc)]
            valores: dict[str, float] = {}
            for n in x["foodNutrients"]:
                campo = NUTRIENTES.get(n["nutrient"]["id"])
                if campo and n.get("amount") is not None:
                    valores.setdefault(campo, round(n["amount"], 2))
            if "kcal" not in valores:
                raise KeyError("sin kcal")
            porciones = porciones_de(x)
            tabla = {}
            for m in filter(None, medidas.split(";")):
                clave, _, etiqueta = m.partition("=")
                tabla[clave] = [round(g, 1) for g in tamanos(etiqueta, porciones)]
            medida, rango = porcion.split()
            if medida != "gramos" and medida not in tabla:
                raise KeyError(f"la porción usa {medida!r}, que no está en las medidas")
            alimentos.append({
                "nombre": nombre, "alias": alias.split(";"), "estado": estado,
                "fdc_id": int(fdc), "base": base, "descripcion": x["description"],
                "por_100": valores, "medidas": tabla,
                "porcion": {"medida": medida, "cantidad": [float(v) for v in rango.split(",")]},
            })
        except (KeyError, ValueError, StopIteration) as exc:
            errores.append(f"{fdc} {nombre}: {exc}")
    if errores:
        print("\n".join(errores))
        return 1

    cabecera = {
        "fuente": "USDA FoodData Central (dominio público)",
        "ediciones": ["SR Legacy 2018-04", "FNDDS 2021-2023 (2024-10-31)"],
        "nota": "Valores por 100 g y gramos por medida: USDA. Medidas por porción: criterio de la app.",
    }
    filas = ",\n".join("  " + json.dumps(a, ensure_ascii=False) for a in alimentos)
    texto = json.dumps(cabecera, ensure_ascii=False, indent=1)[:-2] + ',\n "alimentos": [\n' + filas + "\n ]\n}\n"
    json.loads(texto)
    DESTINO.write_text(texto, encoding="utf-8", newline="\n")
    print(f"{len(alimentos)} alimentos -> {DESTINO} ({len(texto) // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
