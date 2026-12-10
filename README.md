# nivel2-wallet-sweep

Acta y evidencias de la **verificación criptográfica del barrido exhaustivo nivel 2** — cierre de la brecha n.º 1 del auditor (frase de contraseña vacía no probada sobre el espacio completo).

> **Versión sanitizada para repositorio público.** La dirección objetivo se abrevia (`1KfZGv…`), no se transcriben contenidos de listas de frases y se omiten identificadores de infraestructura. Los MD5 de verificación se conservan por ser unidireccionales.

## Resultado certificado

| Parámetro | Barrido principal | Barrido complementario |
|---|---|---|
| Frases probadas | 13 (certificadas por auditor) | Frase vacía + relleno `zzpaddingzz` |
| GPU asignada | GPU 0 | GPU 2 |
| Ejecución (UTC, 10-12-2026) | 03:38 → 13:56:16 | 10:03 → 14:01:16 |
| Duración efectiva | ≈ 10 h 18 min | 238,3 min |
| Velocidad media | ≈ 285 mil candidatos/s | ≈ 740 mil candidatos/s |
| Espacio cubierto | 10,574,807,040 / 10,574,807,040 (100 %) | 10,574,807,040 / 10,574,807,040 (100 %) |
| Supervivientes finales | 551,220,891 (5.213 %) | 87,776,194 (0.830 %) |
| Hallazgos | 0 | 0 |

**Conclusión:** la dirección objetivo **no es producida** por ninguna combinación de: semillas del esquema del script sobre BIP-39 (10,574,807,040 candidatos) × 4 rutas de derivación (`m/44'/0'/0'/0/0`, `m/0'/0/0`, `m/0/0`, `m/1'/0/0`) × las 14 frases relevantes. Total: **158,622,105,600 derivaciones completas sin errores**. Si existe una solución, está fuera del espacio barrido.

## Verificación de integridad (MD5)

| Archivo | MD5 | Coincidencia |
|---|---|---|
| `kernel_nivel2.cl` | `c193aae0e2512077c1fb869f736c37e4` | Idéntico en ambas carpetas |
| `target.txt` | `1de40d1be29ff6584e547968c294279c` | Idéntico en ambas carpetas |
| `words.txt` | `f23506956964fa69c98fa3fb5c8823b5` | Idéntico en ambas carpetas |
| `passphrases.txt` | `04d43bb453b7cde02f11f335dc61c20a` | Principal; 13 frases, MD5 del certificado del auditor |

Auto-tests de arranque superados en ambos barridos: criptografía GPU contra `hashlib` (30 pruebas, 0 fallos) y prueba extremo a extremo con frase plantada en el índice 122.

## Estructura del repositorio

| Archivo | Contenido |
|---|---|
| `ACTA.md` | Acta completa de verificación (texto íntegro, sanitizado) |
| `acta_verificacion_nivel2.pdf` | Acta en PDF (formal, para archivar) |
| `acta_verificacion_nivel2.docx` | Acta en Word (editable) |
| `respaldo_nivel2_publico.tar.gz` | Respaldo sanitizado del caso (sin objetivo completo ni frases) |

## Nota de seguridad

- El respaldo **completo** del caso (con `target.txt` íntegro y las listas de frases) permanece bajo custodia del responsable, **fuera** de este repositorio público.
- Antes de cualquier reanudación del trabajo, verificar los archivos del respaldo contra las huellas MD5 de la tabla superior.
- Pasos siguientes recomendados: validar de nuevo el objetivo con el oracle (paso 0, sin coste), variantes de las 14 frases, rutas de derivación adicionales y, por último, variaciones del esquema de semilla.

## Alcance del certificado

La certificación aplica exactamente al espacio definido por el esquema de combinación del script `nivel2_gpu.py` sobre la lista BIP-39 de 2,048 palabras, con las cuatro rutas listadas y las frases indicadas, frente al objetivo registrado en `target.txt`. Fuera de esos límites no se realiza afirmación alguna.
