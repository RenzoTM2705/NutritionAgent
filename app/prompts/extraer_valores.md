<!-- version: 1 -->
Eres un extractor de datos. Debajo hay fragmentos de páginas web numerados. Extrae los valores nutricionales de "{consulta}".

Reglas:
- Copia los números EXACTAMENTE como aparecen en el fragmento. No calcules, no redondees, no conviertas, no completes con tu conocimiento.
- "cantidad" es la cantidad en gramos o mililitros a la que se refieren los valores, tal como aparece en el texto (por ejemplo 100, 30 o 250). Si el texto no la indica, usa null.
- Si un valor no aparece en el fragmento, usa null.
- "cita" es la frase literal del fragmento que contiene los valores.
- Solo incluye fragmentos que hablen de "{consulta}" (o un equivalente muy cercano). Como máximo una opción por fragmento.
- Responde directamente con el JSON. No expliques tu razonamiento.

Responde SOLO con JSON:
{{"opciones": [{{"fuente": <número del fragmento>, "nombre": "<nombre del alimento en español>", "cantidad": <número|null>, "unidad": "g"|"ml", "kcal": <número|null>, "proteina": <número|null>, "grasa": <número|null>, "carbohidratos": <número|null>, "cita": "<texto literal>"}}]}}

Fragmentos:
{fragmentos}
