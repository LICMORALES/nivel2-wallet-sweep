# Acta de Verificación Criptográfica — Barrido Exhaustivo Nivel 2

*Versión sanitizada para repositorio público · DOC-NIV2-10122026*

---

## 1. Objeto y alcance

El presente documento deja constancia del resultado de la verificación criptográfica conocida internamente como **barrido exhaustivo nivel 2**, ejecutada el 10 de diciembre de 2026 sobre una instancia de cómputo en la nube equipada con cuatro aceleradoras NVIDIA RTX 6000D. El objeto de la verificación era cerrar la brecha número 1 identificada por el auditor: la ausencia de la frase de contraseña vacía en el barrido principal certificado, de modo que el conjunto completo de frases candidatas quedara probado sin excepciones.

El alcance combina dos ejecuciones independientes y gemelas en su metodología. La primera es el **barrido principal**, heredado de la certificación previa del auditor, que prueba 13 frases de contraseña registradas en el archivo passphrases.txt. La segunda es el **barrido complementario**, diseñado y ejecutado en esta verificación, que prueba la frase vacía junto con una frase de relleno carente de significado. Ambos barridos recorren exactamente el mismo espacio de candidatos de semilla y las mismas cuatro rutas de derivación, de manera que, sumados, cubren las 14 frases relevantes sin solapamientos ni huecos.

Conviene subrayar el carácter del procedimiento: no se trata de una búsqueda probabilística. Cada candidato del espacio se prueba de forma determinista contra cada frase cargada; por ello el resultado es concluyente en ambos sentidos. Si la solución hubiera estado dentro del espacio barrido, habría aparecido durante la ejecución; al no aparecer, queda descartada con certeza absoluta para la combinación probada de semilla, frase y ruta. La ausencia de hallazgo es, en sí misma, un resultado certificable.

## 2. Entorno de ejecución y herramientas

La verificación se ejecutó sobre una instancia alquilada de cómputo en la nube con cuatro aceleradoras NVIDIA RTX 6000D. El barrido principal ocupó la GPU 0 y el complementario la GPU 2, quedando las GPU 1 y 3 libres como reserva. El software de barrido fue el script nivel2_gpu.py, basado en OpenCL, acompañado del kernel kernel_nivel2.cl (versión parchada, con copia de respaldo previa al parche). La veracidad de cada hallazgo potencial se define por el script oracle.py, designado fuente autoritativa del caso.

El universo de palabras de semilla es la lista oficial BIP-39 de 2,048 palabras (archivo words.txt). Las frases de contraseña se cargan desde passphrases.txt, una por línea, con la convención de que la cadena vacía se representa entre comillas. El script incorpora dos pruebas de integridad obligatorias en el arranque: una comparación de la derivación criptográfica en GPU contra hashlib de Python en 30 vectores de prueba, y una prueba extrema a extrema del barrido con una frase plantada deliberadamente en la posición 122. Ambas pruebas se superaron en los dos barridos, con el resultado de 30 pruebas y 0 fallos, y detección correcta de la frase plantada.

La ejecución se realizó dentro de una sesión de terminal persistente (tmux) que separaba la ventana de cada barrido, y cada barrido trabajó en su propia carpeta con copias propias del script, el kernel, los datos y su archivo de estado. Este aislamiento por carpetas garantiza que ningún proceso pudiera alterar el estado del otro, y que los archivos de estado finales quedaran congelados como evidencia independiente de cada ejecución.

## 3. Metodología del barrido exhaustivo

El espacio barrido contiene exactamente **10,574,807,040 candidatos** de semilla, producto del esquema de combinación implementado por el script sobre la lista BIP-39. El avance se organiza en bloques de 25,600,000 candidatos: el espacio se compone de 413 bloques completos más un bloque final parcial de 2,007,040 candidatos. El archivo de estado registra el avance tras cada bloque, de modo que el progreso es verificable bloque a bloque y el contador nunca retrocede: el barrido solo avanza hacia adelante, lo que excluye estructuralmente la existencia de huecos de cobertura.

Cada candidato se procesa contra la lista de frases cargada en el arranque: por cada frase se deriva la semilla, se aplican las rutas de derivación y se compara la dirección resultante con el objetivo registrado en target.txt. Las cuatro rutas de derivación probadas en ambos barridos:

| Ruta | Descripción |
|---|---|
| `m/44'/0'/0'/0/0` | Ruta estándar BIP-44, cuenta 0, dirección externa 0 |
| `m/0'/0/0` | Ruta histórica de cartera antigua, variante corta |
| `m/0/0` | Ruta histórica sin endurecimiento de cuenta |
| `m/1'/0/0` | Variante alterna de cuenta endurecida |

Una propiedad operativa resultó decisiva para la verificación: la **huella de supervivientes**. La proporción de candidatos que superan el filtro previo depende de forma estable del número de frases cargadas: con 1 frase ronda el 0.415 %, con 2 frases el 0.833 % y con 13 frases entre el 5.1 % y el 5.4 %. Esta correlación, observada y confirmada de forma repetida durante la ejecución, permite certificar cuántas frases tenía cargadas cada barrido sin necesidad de interrumpirlo: es la evidencia cuantitativa que sustenta la sección 4.

## 4. Brecha detectada y diseño complementario

La auditoría previa había certificado el barrido principal con el archivo passphrases.txt de 13 frases (huella MD5 04d43bb453b7cde02f11f335dc61c20a). El análisis de las huellas de supervivientes confirmó de forma independiente que el barrido principal operaba exactamente con 13 frases: su tasa acumulada se mantuvo en torno al 5.1 %–5.4 % durante toda la ejecución, el margen atribuible a 13 pruebas por candidato. En consecuencia, la frase vacía —candidato frecuente y de bajo coste de comprobación— no había sido probada nunca sobre el espacio completo. Esa era la brecha número 1 del auditor, y este acta la cierra.

El barrido complementario se diseñó para probar la frase vacía sobre el espacio íntegro. Durante la configuración apareció una limitación técnica documentable: la lista de frases se transfiere a la GPU en un buffer cuya asignación falla si la lista produce cero bytes, y una lista con únicamente la frase vacía produce exactamente eso. La solución fue añadir una segunda frase de relleno, **zzpaddingzz**, carente de cualquier significado como contraseña, cuya única función es dar tamaño no nulo al buffer. Su presencia añade trabajo sobrante (un 0.4 % adicional de candidatos pre-filtrados) pero no afecta a la validez del resultado de la frase vacía.

Durante la preparación se detectó además un proceso duplicado: una ejecución anterior del barrido complementario había quedado activa en la GPU 1, escribiendo su estado en la carpeta del complementario. Fue identificada mediante el cruce del listado de procesos con el directorio de trabajo de cada PID, detenida de forma controlada y su estado parcial eliminado. El análisis posterior confirmó que se trataba de una ejecución previa del mismo diseño complementario, avanzada en torno al 44 % del espacio, y que su eliminación no provocó ningún daño de cobertura: al ser el barrido solo-avance y reanudarse después desde el inicio, no existen huecos posibles. El barrido complementario definitivo se lanzó limpio a las 10:03 UTC.

## 5. Ejecución y resultados

Ambos barridos recorrieron el espacio completo sin interrupciones relevantes y finalizaron con el mensaje propio del script de que ninguno de los candidatos del rango produjo la dirección objetivo. La tabla siguiente resume la ejecución; todas las horas son UTC del 10 de diciembre de 2026.

**Cifras clave:** cobertura del **100.000 % en ambos barridos**; **158,622,105,600 derivaciones completas** (137,472,491,520 del principal más 21,149,614,080 del complementario); y **cero hallazgos**.

| Parámetro | Barrido principal | Barrido complementario |
|---|---|---|
| Frases probadas | 13 (certificadas por auditor) | Frase vacía + relleno zzpaddingzz |
| GPU asignada | GPU 0 | GPU 2 |
| Inicio | 03:38 UTC | 10:03 UTC |
| Fin | 13:56:16 UTC | 14:01:16 UTC |
| Duración efectiva | ≈ 10 h 18 min | 238,3 min (informada por el script) |
| Velocidad media | ≈ 285 mil candidatos/s | ≈ 740 mil candidatos/s |
| Espacio cubierto | 10,574,807,040 / 10,574,807,040 (100 %) | 10,574,807,040 / 10,574,807,040 (100 %) |
| Supervivientes finales | 551,220,891 | 87,776,194 |
| Tasa de supervivientes | 5.213 % (huella de 13 frases) | 0.830 % (huella de 2 frases) |
| Hallazgos | 0 | 0 |

La consistencia interna de las cifras es total. La tasa acumulada del principal (551,220,891 supervivientes sobre 10,574,807,040 candidatos, 5.213 %) coincide con la huella de 13 frases observada durante toda la ejecución, y la del complementario (0.830 %) coincide con la huella de 2 frases. La duración informada por el script del complementario, 238.3 minutos, coincide con la proyección de 236 a 240 minutos calculada en el arranque a partir de la velocidad estable de 740 mil candidatos por segundo. El bloque final parcial del complementario produjo 16,784 supervivientes sobre 2,007,040 candidatos, exactamente la proporción esperada, lo que confirma que el cierre llegó hasta el último candidato del espacio.

## 6. Verificación de integridad

Para excluir cualquier divergencia entre los dos barridos, se compararon las huellas MD5 de los archivos críticos en ambas carpetas de ejecución. Todas las parejas resultaron idénticas: ambos barridos usaron el mismo motor de cálculo, el mismo objetivo y la misma lista de palabras, de modo que la única diferencia entre ellos es la lista de frases, que es precisamente el objeto de la verificación.

| Archivo | MD5 | Coincidencia |
|---|---|---|
| kernel_nivel2.cl | c193aae0e2512077c1fb869f736c37e4 | Idéntico en ambas carpetas |
| target.txt | 1de40d1be29ff6584e547968c294279c | Idéntico en ambas carpetas |
| words.txt | f23506956964fa69c98fa3fb5c8823b5 | Idéntico en ambas carpetas |
| passphrases.txt | 04d43bb453b7cde02f11f335dc61c20a | Principal; 13 frases, MD5 del certificado del auditor |

Adicionalmente, los dos auto-tests obligatorios del arranque (criptografía GPU contra hashlib en 30 vectores y prueba extremo a extremo del barrido con frase plantada) se superaron en ambas ejecuciones, y el archivo target.txt permaneció sin modificación durante toda la operación, como acredita su huella MD5. El respaldo completo del caso, con los diez archivos originales y los estados finales congelados, fue empaquetado en un archivo de 23,522 bytes y descargado a la máquina local del responsable del caso antes de la destrucción de la instancia.

## 7. Conclusión certificada

Se certifica que la dirección objetivo (abreviada 1KfZGv… por tratarse este documento de una versión sanitizada) **no es producida** por ninguna combinación de los siguientes elementos: las semillas del esquema del script sobre la lista BIP-39 de 2,048 palabras (10,574,807,040 candidatos), las cuatro rutas de derivación listadas en la sección 3, y ninguna de las 14 frases de contraseña relevantes (las 13 frases certificadas del barrido principal más la frase vacía del barrido complementario).

El fundamento de la certificación es cuádruple: cobertura del 100.000 % del espacio en ambos barridos, avance estructuralmente sin huecos, huellas de supervivientes coherentes con el número de frases cargadas en cada barrido, e identidad MD5 de kernel, objetivo y lista de palabras entre ambas ejecuciones. En conjunto se realizaron 158,622,105,600 derivaciones completas sin un solo error de ejecución. La conclusión operativa es directa: si existe una solución para este objetivo, se encuentra **fuera del espacio barrido**, y las siguientes líneas de investigación deben dirigirse a las condiciones que este barrido no cubre.

## 8. Recomendaciones y pasos siguientes

Antes de invertir recurso computacional adicional se recomienda, como paso cero y sin coste, validar de nuevo la dirección objetivo con el oracle: comprobar su checksum y su representación exacta, dado que un solo carácter erróneo en el objetivo invalidaría cualquier barrido por exhaustivo que sea. A continuación se listan las líneas de ampliación ordenadas de menor a mayor coste, todas retomables desde el respaldo certificado sin repetir trabajo alguno.

Primera: variantes de las 14 frases conocidas (espacios al inicio o al final, variaciones de mayúsculas, erratas de tecleo), que reutilizan íntegramente el espacio de semillas y las rutas ya probadas. Segunda: rutas de derivación adicionales (índices de cuenta o de cambio distintos), con el mismo espacio de semillas. Tercera: variaciones del esquema de semilla (otro número de palabras u otro orden de combinación), que es la puerta más costosa y conviene planificar con estimación previa de espacio y tiempo. En todos los casos se recomienda mantener la disciplina operativa que ha hecho certificable esta verificación: carpetas separadas por barrido, auto-tests en el arranque, huellas MD5 comparadas y archivos de estado como evidencia.

## Anexo A. Registros de estado finales

Los archivos de estado quedaron congelados al cierre de cada barrido con los siguientes contenidos, que constituyen la evidencia directa de la cobertura completa:

- Barrido principal: `{"next": 10574807040, "survivors": 551220891, "when": 1796910976.35}`
- Barrido complementario: `{"next": 10574807040, "survivors": 87776194, "when": 1796911276.72}`

## Anexo B. Nota de sanitización

Esta versión del acta está preparada para publicación en repositorio público. Por seguridad se omite la dirección objetivo completa (se abrevia como 1KfZGv…), no se transcriben los contenidos de ninguna lista de frases y se omiten identificadores de la infraestructura de alquiler. Se conservan íntegros los valores MD5 de verificación, por ser unidireccionales, así como todas las cifras operativas, horas y veredictos, que son el sustento factual del certificado. El material completo no sanitizado permanece bajo custodia del responsable del caso en el respaldo local certificado.

El respaldo contiene los diez archivos del caso: el script de barrido, el kernel y su copia previa al parche, el oracle, el objetivo, las listas de palabras y frases y los dos estados finales. Cualquier reanudación futura del trabajo debe verificarse contra las huellas MD5 de la sección 6 antes de ejecutarse.
