# Recepcionista de IA (demo de $0)

Recepcionista de IA para veterinarias: WhatsApp (Cloud API oficial de Meta), llamada por voz desde una página web
(Whisper + Kokoro) y panel. Corre en la laptop. Lee primero:

- @PLAN-RECEPCIONISTA.md: qué se construye, fases y reglas fijas.
- @CONTRATOS.md: tablas, API, variables, puertos y formatos que las 4 partes comparten. **Es la ley.**

## Reglas de trabajo

1. **No abras ni toques la carpeta de `cocina-en-orden`.** Lo que sirve de ahí ya está copiado en cada
   carpeta (`_referencia/` o el código base).
2. **Cada subagente trabaja solo dentro de su carpeta** (`supabase/`, `backend/`, `panel/` o `voz/`). No crea, borra
   ni cambia archivos fuera de ella, ni siquiera para "arreglar" algo de otra parte.
3. **Nadie cambia `CONTRATOS.md`, `PLAN-RECEPCIONISTA.md` ni este archivo.** Si el contrato te estorba, sigue el contrato
   tal como está y escribe tu propuesta en `<tu carpeta>/NOTAS.md`, en la sección "Cambios que propongo al contrato".
4. `_referencia/` es solo para leer: no se importa desde el código ni se modifica.
5. Las llaves (`.env`, `.env.local`) nunca se muestran, no se escriben en el chat y no se suben a git. Solo se crea
   `.env.example` con los nombres de las variables y sin valores reales.
6. **Sin llaves reales en la Fase 1.** Las pruebas no usan la red:
   - Supabase se reemplaza con PGlite o con dobles falsos.
   - Meta y la IA se simulan.
7. Antes de terminar, corre tus pruebas y deja en `<tu carpeta>/NOTAS.md`: cómo se instala y corre, qué probaste (con
   el resultado real), qué quedó pendiente y los cambios que propones al contrato.
8. Textos para el usuario del panel y para los clientes: español de México, sencillo y sin términos técnicos.
9. No hagas commits ni push. Claude principal integra en la Fase 2.

## Comandos (los completa cada parte en su NOTAS.md)

- Base de datos: `cd supabase/pruebas && npm install && npm test`
- Backend: `cd backend && .venv\Scripts\python -m pytest -q -p no:cacheprovider`
- Panel: `cd panel && npm install && npm run build && npm run lint`
- Voz: `cd voz && .venv\Scripts\python -m pytest -q -p no:cacheprovider`
