# SIRA — Vista de Login

Documentación del proyecto: pantalla de **inicio de sesión** de **SIRA
(Sistema Integrado de Registro y Aprobación)**, la plataforma administrativa
para cargar, filtrar y auditar solicitudes y casos de atención ciudadana e
institucional (categorías como Infraestructura, Salud, entre otras).

Layout dividido (split screen) estilo SaaS administrativo, **con el panel de marca
a la izquierda y el formulario a la derecha**:

- **Panel derecho (formulario):** correo/usuario, contraseña con
  mostrar/ocultar, «Recordar sesión», recuperación de contraseña y botón
  principal «Iniciar sesión».
- **Panel izquierdo (marca):** isotipo **blanco**, grande y **sin fondo**
  (transparente sobre el azul), significado de la sigla, descripción de la
  plataforma y tres beneficios clave con iconos.
- **Manchas institucionales:** formas orgánicas azules fijas en los bordes
  de la página (onda superior a la derecha), con movimiento lento (morph + respiración + deriva).

> **Aviso sobre autenticación:** el envío está **simulado** (sin backend).
> Con credenciales válidas en formato se muestra un mensaje de éxito y el
> formulario se limpia; nada se envía ni se almacena. La §10 explica cómo
> conectar la autenticación real.

---

## 1. Inicio rápido

### Requisitos

| Herramienta | Versión |
|---|---|
| Node.js | `18.20.8`, `^20.3.0` o `>=22.0.0` (engines de Astro 5.18.2) |
| npm | `>=9.6.5` |

### Comandos

```bash
npm install     # instala dependencias (Astro 5.18.2)
npm run dev     # servidor de desarrollo → http://localhost:4321
npm run build   # genera el sitio estático en dist/
npm run preview # sirve dist/ localmente para probar el build
npm run check   # chequeo de tipos (puede pedir @astrojs/check y typescript)
```

El build es **estático**: `dist/` se publica en cualquier hosting de archivos
y debe servirse desde la **raíz** del dominio (los assets usan rutas absolutas
`/_astro/...`). Abrir `dist/index.html` con `file://` no carga estilos.

---

## 2. Estructura del proyecto

```
├── astro.config.mjs            # configuración de Astro (salida estática)
├── package.json                # "sira-login": scripts + dependencia astro
├── tsconfig.json               # TypeScript estricto (astro/tsconfigs/strict)
├── .gitignore                  # dist/, .astro/, node_modules/, .env
├── README.md                   # este documento
│
├── src/
│   ├── assets/
│   │   ├── logo.png            # isotipo BLANCO procesado (transparente, §6)
│   │   └── favicon.png         # isotipo blanco sobre cuadro azul (pestaña)
│   ├── styles/
│   │   └── global.css          # tokens de diseño, base, campos y keyframes blob
│   ├── layouts/
│   │   └── BaseLayout.astro    # <html>/<head>, favicon, título y <slot>
│   ├── components/
│   │   ├── LoginCard.astro     # tarjeta split: marca (izq.) + formulario (der.)
│   │   ├── LoginForm.astro     # formulario y validación (TypeScript)
│   │   ├── BrandPanel.astro    # panel izquierdo: logo sin fondo + beneficios
│   │   ├── PageBlobs.astro     # manchas institucionales del borde izquierdo
│   │   ├── TextField.astro     # campo de texto reutilizable
│   │   └── PasswordField.astro # contraseña + toggle mostrar/ocultar
│   └── pages/
│       └── index.astro         # ruta "/" — manchas + tarjeta sobre BaseLayout
│
├── dist/                       # salida compilada (no editar a mano)
│
└── Referencias (no se usan en runtime):
    └── paleta de colores.jpeg  # hoja de paleta ORIGINAL (identidad previa)
```

> **Nota de paleta:** la primera iteración usó la paleta morada/naranja de
> `paleta de colores.jpeg`. La dirección actual del producto (brief SaaS
> institucional) define la paleta azul de la §3, vigente en código. El
> isotipo vigente es la versión **blanca monocromática** del logo, mostrada
> **grande y sin fondo** sobre el panel azul, donde lleva contraste pleno
> sin necesitar halo ni marco (§6).

---

## 3. Tokens de diseño

La fuente única de verdad cromática es `:root` en `src/styles/global.css`.
Los únicos hex literales de marca son los cinco del brief; el resto se deriva
con `color-mix()`.

### 3.1 Paleta institucional vigente

| Token CSS | Hex | Uso |
|---|---|---|
| `--color-primary` | `#281D52` (azul oscuro de la paleta original) | Foco, enlaces, panel izquierdo, manchas azules |
| `--color-background` | `#F8FAFC` | Fondo claro de página |
| `--color-surface` | `#FFFFFF` | Tarjeta e inputs (el logo ya no usa insignia) |
| `--color-border` | `#E2E8F0` | Bordes sutiles de tarjeta e inputs |
| `--color-text` | `#0F172A` | Texto principal |
| `--color-accent-warm` | `#F38C1E` (naranja “Acento/Acción” original) | CTA primario «Iniciar sesión» (texto `#281D52`) y mancha inferior derecha |
| `--color-detail-warm` | `#FFB24D` (amarillito “Detalle Cálido” original) | Detalles mínimos: iconos de beneficios |

### 3.2 Tokens derivados (solo `color-mix()`)

| Token | Derivación | Uso |
|---|---|---|
| `--color-primary-dark` | primary 82% + text 18% | Hover de enlaces |
| `--color-accent` | alias de accent-warm | Compatibilidad de componentes (CTA) |
| `--color-accent-warm-dark` | accent-warm 84% + primary 16% | Hover del CTA primario |
| `--color-text-secondary` | text 60% + surface 40% | Subtítulos, etiquetas de ayuda, iconos, mancha slate |
| `--color-border-strong` | text-secondary 55% + surface | Borde de input en hover |
| `--color-panel-start/end` | primary 78%/92% + text | Degradado del panel izquierdo |
| `--color-focus-ring` | primary 18% + transparente | Halo de foco en inputs |
| `--color-shadow` | text 12% + transparente | Sombra suave de la tarjeta |

**Sistema cálido/frío:** el azul oscuro solo se leía plano, así que el
calor de la paleta original se dosifica (≈80% base azul/neutra, ≈15% luz,
≈5% cálido): el CTA va en naranja con texto oscuro —blanco sobre
`#F38C1E` da 2.45:1 y no pasa; `#281D52` sobre naranja da 6.18:1— y el
amarillito `#FFB24D` nunca lleva texto blanco encima (1.79:1), solo
iconos y manchas decorativas.

**Modo oscuro:** selector `:root[data-theme="dark"]` en `global.css` que
redefine solo los tokens mutables —fondo `#0D0B21`, superficie `#201C38`,
texto `#F4F3FA`, borde `#39345F`, error `#F87171` (5.91:1) y primario
lavanda claro `#A79BFF` (6.83:1 sobre la superficie, para que enlaces,
eyebrow y focos sigan legibles)—. El panel **no** se invierte: degradado y
textos usan las constantes fijas `--color-brand-dark` (`#281D52`) y
`--color-on-dark` (blanco, 15.36:1), y el CTA conserva texto índigo oscuro
sobre el naranja en ambos temas. El tema inicial lo fija un script inline
en `BaseLayout` antes del primer pintado (elección guardada en
`localStorage` `sira-theme`, si no `prefers-color-scheme` del sistema) y se
conmuta con el toggle de `LoginForm`, cuya etiqueta muestra el **estado**
(«Modo oscuro activado» / «Modo oscuro desactivado», con `aria-pressed`
sincronizado y persistencia en `localStorage`).

**Semánticos funcionales** (feedback, no marca): `--color-error: #DC2626` y
su fondo al 6%; el estado de éxito reutiliza tonos primary/text.

### 3.3 Forma, tipografía y movimiento

- **Radios:** tarjeta `1rem`, inputs y botón `0.75rem` — registro geométrico,
  sobrio (`--radius-card`, `--radius-input`, `--radius-button`).
- **Tipografía:** **Inter** (400–800) cargada desde Google Fonts en
  `BaseLayout.astro` (`<link>` + `preconnect`, `display=swap`), primera en
  `--font-sans` con respaldo en la pila del sistema (`system-ui,
  -apple-system, "Segoe UI", Roboto, …`) si no hay red. Jerarquía: eyebrow
  `0.78rem` uppercase, H1 `1.7–2rem`/750, titular del panel
  `1.65–2.15rem`/600 (semibold, sin barra lateral), cuerpo `0.9–1rem`.
- **Movimiento:** transiciones de 160 ms para controles. Las manchas de
  página y los brillos del panel comparten tres keyframes globales en
  `global.css`: `blob-morph` (deforma el `border-radius`), `blob-breathe`
  (escala 1→1.06) y `blob-drift` (traslada con `--drift-x/--drift-y`).
  Animaciones lentas (7–20 s) y alternadas, desfasadas por mancha. Además,
  un cuarto keyframe global `rise-in` (subida + fade de 0,55–0,6 s) anima la
  **entrada escalonada** de los bloques al cargar: héroe de marca → titular →
  descripción → beneficios (uno por uno) → pie, y en el formulario
  encabezado → formulario → ayuda, con `animation-delay` de 0,1–0,68 s. El
  formulario entra como bloque entero para que sus campos nunca repitan la
  animación al cambiar los estados de validación. Todo movimiento (incluidos
  los delays) se anula con `prefers-reduced-motion`.

---

## 4. Componentes

### 4.1 `src/layouts/BaseLayout.astro`

Esqueleto HTML común. Props opcionales `title` ("SIRA — Iniciar sesión") y
`description` ("Accede a SIRA, Sistema Integrado de Registro y Aprobación,
para gestionar solicitudes y casos."). Importa `global.css`, usa
`src/assets/favicon.png` como favicon (el isotipo blanco compuesto sobre un
cuadro azul oscuro `#281D52`, porque transparente se perdería en pestañas claras)
y expone `<slot />`. Incluye el script inline de tema (§3.2) que fija
`data-theme` antes del primer pintado, sin flash.

### 4.2 `src/pages/index.astro` (ruta `/`)

```astro
<BaseLayout>
  <PageBlobs />
  <main class="page">
    <LoginCard />
  </main>
</BaseLayout>
```

Centra la tarjeta a pantalla completa (`100dvh`, padding fluido). Las
manchas (`PageBlobs`) van **detrás** de la tarjeta (`position: fixed`,
`z-index: 0`) y ancladas a los bordes: abajo del lado del panel de marca (izquierda)
y la onda superior a la derecha.

### 4.3 `src/components/LoginCard.astro`

La tarjeta split: grid **`1.05fr` (marca) / `1fr` (formulario)**, fondo
blanco, borde `#E2E8F0`, radio `1rem` y sombra suave. El orden DOM es
marca primero y formulario después (en desktop se lee izquierda→derecha);
en móvil la marca va primera también por DOM, sin duplicar componentes. `aria-labelledby="login-title"` referencia el H1.

### 4.4 `src/components/LoginForm.astro` (panel derecho)

Columna centrada de ancho máximo `25rem`:

- **Encabezado:** eyebrow «Acceso seguro», H1 «Iniciar sesión» y
  bajada formal para operadores/administradores.
- **Formulario** `novalidate` (validación propia en TS): `TextField`,
  `PasswordField`, fila de opciones (**Recordar sesión** + enlace de
  recuperación), región de estado y botón primario «Iniciar sesión» en
  naranja cálido (`--color-accent-warm`) con texto azul oscuro.
- **Ayuda inferior:** «¿No tienes una cuenta? Solicítala
  al administrador del sistema.» — coherente con el modelo de usuarios
  aprobados por un administrador (sin autorregistro público).
- **Toggle de tema:** pastilla absoluta en la esquina superior derecha del
  panel (sin altura de layout) cuya etiqueta muestra el estado —«Modo
  oscuro activado» con sol, «Modo oscuro desactivado» con luna—; iconos
  intercambiados por CSS según `data-theme`, etiqueta y `aria-pressed`
  sincronizados al cargar y al conmutar; la elección persiste en
  `localStorage` (`sira-theme`).
- **Script (TypeScript):** validación, errores por campo, envío simulado con
  estado de carga y aviso para enlaces demo (ver §5).

### 4.5 `src/components/BrandPanel.astro` (panel izquierdo)

Degradado azul primary→oscuro con un brillo radial oscuro suave en el borde
inferior izquierdo, animado con `blob-morph`/`blob-breathe` (movimiento
ambiental lento, sin parallax). Contenido:

1. **Héroe de marca:** el isotipo **blanco, grande y sin fondo** (ancho
   `8rem` en desktop, `5rem` en móvil). Sin caja, sin borde, sin halo: la
   transparencia del PNG procesado (§6) deja ver el panel y el blanco sobre
   el azul lleva contraste pleno por sí solo.
2. **Wordmark y sigla:** «SIRA» en `2rem`/800 con tracking amplio y la línea
   «Sistema Integrado de Registro y Aprobación».
3. **Descripción:** titular «Del registro a la aprobación, sin perder ningún caso» y texto
   formal sobre carga, filtrado y auditoría por categoría.
4. **Tres beneficios con icono** (cuadro translúcido cálido + SVG inline
   en amarillito `#FFB24D` sobre el panel oscuro):
   - *Carga masiva desde Excel* — importación `.xlsx`/`.csv` de registros.
   - *Control y aprobación de casos* — filtros por categoría (Infraestructura,
     Salud…), búsqueda por solicitante/caso y estados Aprobado/Pendiente/Rechazado.
   - *Métricas en tiempo real* — dashboard con gráficas vinculadas a filtros.
5. **Pie:** «Acceso restringido a operadores y administradores autorizados»
   con icono de candado. Empujado al fondo con `margin-top: auto`.

En móvil (<760 px) el panel se compacta a una franja superior centrada: solo
quedan logo, nombre y sigla; descripción, beneficios y pie se ocultan para
priorizar la tarea de ingreso (§7).

### 4.6 `src/components/PageBlobs.astro` (manchas de página)

Tres manchas orgánicas sólidas, solo CSS (sin assets de imagen), fijas a
los bordes del viewport y **en los bordes** (abajo a la izquierda; onda superior a la derecha):

| Mancha | Posición | Color | Movimiento |
|---|---|---|---|
| `--tr` (arriba) | Esquina superior derecha, cortada por el borde | Degradado primary → panel-start | morph + breathe + drift (-1.25rem, 1rem) |
| `--bl` (abajo) | Esquina inferior izquierda, cortada por el borde | Degradado panel-end → slate 130%, opacidad 0.85 | morph + breathe + drift (1.5rem, -1.25rem), fases distintas |
| `--br` | Esquina inferior derecha (eco del CTA) | Sólido `--color-accent-warm` (`#F38C1E`, el mismo del botón) | morph + breathe + drift suave |

Criterio institucional: solo azules y grises azulados de la paleta, tamaños
grandes y recortados por el borde (se leen como forma de fondo, no como
objetos), y movimiento lento en tres propiedades independientes para que no
parezca que «flotan» de forma juguetona. En móvil las esquinas se reducen vía
`min(..., vw/vh)`.

> Si en el futuro se entregan PNG/SVG exactos de las manchas, se reemplazan
> los `<span>` por `<Image>` dentro de este componente sin tocar el resto.

### 4.7 `src/components/TextField.astro`

Campo reutilizable. Props: `id`, `label`, `placeholder?`, `autocomplete?`
(por defecto `off`). Fija la estructura accesible (label + control + slot de
icono + párrafo de error) y deriva el id del error como `` `${id}-error` ``,
convención que consume el script de validación. El envoltorio lleva
`data-field={id}` y, en error, `data-invalid="true"`.

### 4.8 `src/components/PasswordField.astro`

Campo de contraseña autocontenido: etiqueta, icono de candado, input
`type="password"` (`autocomplete="current-password"`) y botón toggle con
doble icono: **ojo abierto** en reposo (contraseña oculta) y **ojo completo
con una barra diagonal gruesa** cuando la contraseña está visible —la
rayita significa «no ver / ocultar» y anticipa la acción del próximo clic—.
El toggle alterna el tipo, `aria-pressed` y `aria-label` («Mostrar/Ocultar
contraseña»), sincroniza los SVG —con `.visibility-toggle svg[hidden]{display:none}`,
necesario en algunos navegadores— y devuelve el foco al input. Al enviarse
el formulario con éxito, la contraseña vuelve al modo oculto (ojo abierto).
La recuperación de contraseña vive en la fila de opciones de `LoginForm`.

---

## 5. Formulario: validación y estados

| Campo | `id` | Autocomplete | Reglas |
|---|---|---|---|
| Correo electrónico o usuario | `identifier` | `username` | Obligatorio; con `@` debe cumplir `/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/`; sin `@`, mínimo 3 caracteres |
| Contraseña | `password` | `current-password` | Obligatoria; mínimo 6 caracteres |
| Recordar sesión | `remember-session` | — | Checkbox nativo (`accent-color` primary); sin efecto hasta conectar backend |

### 5.1 Estados del campo

| Estado | Señal |
|---|---|
| Reposo / hover | Borde `#E2E8F0` → borde reforzado |
| Foco | Borde primary + halo 3 px primary 18% |
| Error | Fondo rojo 6%, borde/texto `#DC2626`, mensaje con icono «!», `aria-invalid="true"`, `role="alert"` |
| Carga (botón) | Spinner + «Iniciando sesión…», botón deshabilitado con `aria-busy` |

**Cuándo se valida:** al perder foco si hay texto; al escribir solo si el
campo ya está en error; siempre al enviar (con salto de foco al primer
inválido). La región `#form-status` (`role="status"`, `aria-live="polite"`)
anuncia éxito/carga/avisos sin mover el foco.

### 5.2 Envío simulado y enlaces demo

Válido el formato, el botón entra en carga 1.3 s y luego se anuncia:
«Inicio de sesión simulado correctamente. Conecta este formulario con tu
backend para autenticar operadores y administradores.», se limpia el
formulario y la contraseña vuelve a modo oculto. El enlace de recuperación
lleva `data-demo-link`: el script lo intercepta y muestra un aviso hasta
que exista la pantalla real.

---

## 6. El logo: transparencia, tamaño y contraste sin fondo

El isotipo original de trabajo es la versión **blanca** sobre fondo
**negro horneado** (896×1120). La copia vigente en `src/assets/logo.png`
(422×543, la que usa la página) se procesó una vez con ImageMagick desde
ese original:

```bash
magick logo.png -fuzz 12% -trim +repage \
  -fuzz 12% -transparent black \
  -bordercolor none -border 24 src/assets/logo.png
```

Recorte del excedente, negro→transparente con tolerancia (el blanco queda
opaco y los píxeles de borde se funden suaves), y aire transparente
perimetral. Los huecos internos del isotipo (los círculos) también quedan
transparentes: sobre el panel se ven como azul, que es el comportamiento
correcto para una marca monocromática.

**Presentación actual:** logo blanco **grande y sin fondo** sobre el panel
azul izquierdo — sin insignia, sin caja, sin borde, sin halo ni sombra. El
blanco puro sobre el degradado `primary` tiene contraste pleno, así que la
marca se lee como parte del panel sin apoyos decorativos. `astro:assets`
(`<Image width={288}>`) preserva la proporción y optimiza a WebP.

**Favicon:** como el isotipo es blanco y transparente, en una pestaña clara
sería invisible; por eso existe `src/assets/favicon.png` (512×512): el
mismo logo compuesto sobre un cuadro sólido `#281D52` (el primario oscuro
vigente), generado con
`magick -size 512x512 xc:'#281D52' \( src/assets/logo.png -resize 400x400 \)
-gravity center -composite -depth 8 src/assets/favicon.png`.

> Iteraciones descartadas: (1) insignia blanca geométrica — funcionaba,
> pero se sentía «una caja más» y achicaba el logo; (2) mancha de pintura
> irregular — competía con el logo por el foco y rompía la sobriedad
> institucional; (3) el isotipo a color (morado/naranja) sin fondo —
> necesitaba un halo difuso para no perderse sobre el azul. La versión
> blanca resuelve el contraste de raíz, sin marco ni halo.

---

## 7. Responsive (breakpoint 760 px)

| Aspecto | ≥ 760 px | < 760 px |
|---|---|---|
| Tarjeta | Split 1.05fr (marca) / 1fr (formulario) | Apilada: marca arriba, formulario abajo (orden DOM) |
| Panel izquierdo | Completo (logo, descripción, 3 beneficios, pie) | Franja compacta centrada: logo + SIRA + sigla |
| Formulario | Columna centrada de 25 rem a la derecha | 100% con padding reducido |
| Manchas | 3 formas (onda superior derecha índigo, ancla inferior izquierda, esquina inferior derecha naranja) | Esquinas reducidas con `min()` |
| Opciones | «Recordar sesión» y recuperación en una fila | Pueden envolverse en dos líneas |

## 8. Accesibilidad

- Etiquetas asociadas y `autocomplete` correcto para gestores de contraseñas.
- Errores: color + texto persistente + `aria-invalid` + `role="alert"`.
- Toggle de contraseña etiquetado y con estado; foco visible en todos los controles.
- Foco al primer campo inválido al enviar; anuncios por región `aria-live`.
- Decoración con `aria-hidden="true"` (manchas y brillos no se anuncian).
- `prefers-reduced-motion`: detiene morph/breathe/drift y el shake de error.
- Contraste AA: texto `#0F172A` sobre blanco y blanco sobre los tramos del
  degradado azul del panel (incluido el isotipo blanco sobre el azul).

## 9. Build y despliegue

```bash
npm run build    # → dist/ (HTML + _astro/ con JS, CSS e imágenes WebP)
npm run preview  # prueba el build en http://localhost:4321
```

Salida estática sin adapter; publicar `dist/` desde la raíz de un dominio o
subruta con rutas absolutas resueltas. `dist/`, `.astro/` y `node_modules/`
están en `.gitignore`.

## 10. Conectar un backend real

1. Reemplazar el `setTimeout` de `LoginForm.astro` por `fetch` POST al
   endpoint de login (correo/usuario, contraseña y `remember-session`).
2. El servidor valida en backend y responde con cookie de sesión
   `HttpOnly + Secure + SameSite`; «Recordar sesión» mapea a expiración larga.
3. Mapear el 401 a `showStatus(msg, "error")` y/o `setError()` por campo.
4. Nunca persistir la contraseña en el navegador ni enviarla sin TLS.
5. Quitar `data-demo-link` del enlace de recuperación al crear esa pantalla.

## 11. Extensiones habituales

- **Color de marca:** editar el token en `:root` de `global.css` (las
  manchas y el panel se derivan de ahí automáticamente).
- **Manchas propias (PNG/SVG):** reemplazar los `<span>` de `PageBlobs.astro`
  por `<Image>` manteniendo posición y `z-index`.
- **Nuevo campo:** usar `<TextField>` y registrar su validación en el script
  de `LoginForm.astro` siguiendo `validateIdentifier`/`validatePassword`.
- **Nueva página** (p. ej. registro de casos): envolver con `BaseLayout` y el
  mismo fondo claro; reutilizar tokens y primitivas de campo.
- **Logo nuevo:** reprocesar según §6 y reemplazar `src/assets/logo.png`.
- **Intercambiar columnas:** el orden visual vive en `LoginCard.astro`
  (grid; la marca va primera en el DOM y lidera también en móvil).

## 12. Solución de problemas

| Síntoma | Causa | Solución |
|---|---|---|
| Sin estilos desde `file://` | Assets con rutas absolutas | Usar `npm run preview` |
| Puerto 4321 ocupado | Otro `astro dev` activo | `npm run dev -- --port 4323` |
| El botón de tema no refleja el cambio | Caché del navegador o tema guardado | Ctrl+F5; borrar `localStorage.sira-theme` vuelve al modo del sistema |
| Logo con caja negra en el editor | Se abrió el original de la raíz | El asset válido es `src/assets/logo.png` |
| El logo no se ve en la pestaña/fondo claro | Es blanco y transparente por diseño | Usar solo sobre el panel azul; favicon ya compuesto sobre azul (§6) |
| Manchas tapan la tarjeta | `z-index` alterado | `.page-blobs` debe quedar en `z-index: 0` y `.page` por encima |
| «Acepta» cualquier clave con formato válido | Envío simulado, sin backend | Ver §10 |

## 13. Decisiones de diseño (resumen)

1. **Marca a la izquierda, formulario a la derecha:** el panel azul abre la
   lectura y concentra la decoración (manchas del mismo lado); la tarea de
   ingreso queda a la derecha, lista para completarse.
2. **Paleta sobria azul/gris** con errores en rojo semántico; el isotipo es
   blanco monocromático, así que no introduce un segundo color de marca.
3. **Logo blanco, grande y sin fondo:** la marca se integra al panel en vez
   de ir en una insignia; el blanco sobre azul resuelve el contraste sin
   halo, marco ni sombra.
4. **Manchas institucionales:** mismas formas orgánicas de la primera
   iteración, pero solo en azules/gris azulado, ancladas a los bordes (onda superior a la derecha) y con
   movimiento lento — presencia sin ruido, para que el login no se vea plano
   ni informal.
5. **Sin autorregistro:** las cuentas las aprueba un administrador, coherente
   con el Panel de Gestión de Usuarios del flujo principal.
6. **Componentes Astro pequeños y tipados** (campos reutilizables, layout
   común); el backend se conecta en un único punto del script.

