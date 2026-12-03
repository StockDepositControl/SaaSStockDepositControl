# Guía Paso a Paso — Demo en Vivo (Notebook + Escaneo Web en Teléfono)

Esta guía resume el procedimiento completo para preparar, ejecutar y reiniciar una **demo presencial de ~10 minutos** usando tu notebook (`http://localhost:8080`) junto con un **teléfono móvil escaneando códigos de barras EAN-13 desde el navegador web** a través de un túnel HTTPS automático.

---

## 1. Preparación previa (5 minutos antes de la reunión)

### Paso 1.1 — Levantar todo el entorno + túnel HTTPS con un solo comando

Desde la raíz del repositorio:

```bash
# Primera vez (o después de cambios locales en backend/frontend):
./scripts/devops/demo.sh start --build

# En demos posteriores (imágenes ya construidas):
./scripts/devops/demo.sh start
```

**Qué hace automáticamente este comando:**
1. Verifica que `.env` **no apunte a una base de datos externa** (guardia de seguridad: aborta si `DB_HOST != mariadb` o si existe alguna `*_DATABASE_URL` seteada).
2. Si no existe `.env`, lo crea desde `.env.example` (`chmod 600`) con `SECRET_KEY` y contraseñas locales sincronizadas.
3. Levanta `mariadb`, `backend`, `web` (con `DEMO_MODE=true` solo en runtime) y `proxy` (`:8080`).
4. Espera a que `/api/v1/health` reporte las 3 bases de datos conectadas (`healthy`).
5. Ejecuta el `seed` con los **500 artículos** y los **4 Artículos Estrella (`DEMO-001`..`DEMO-004`)**.
6. Inicia el **túnel HTTPS** para el teléfono:
   - Si `CLOUDFLARE_TUNNEL_TOKEN` está vacío en `.env` → levanta automáticamente un **Quick Tunnel** (`https://<slug>.trycloudflare.com`), sin cuenta ni configuración previa.
   - Si `CLOUDFLARE_TUNNEL_TOKEN` está configurado → levanta tu túnel fijo de Cloudflare Zero Trust (si definís `DEMO_PUBLIC_URL` en `.env`, la imprime en el resumen).

Al finalizar, la terminal imprimirá el **DEMO CHEAT SHEET** con:
- **Local URL:** `http://localhost:8080`
- **HTTPS tunnel:** `https://<slug>.trycloudflare.com`
- **Barcode sheet:** `docs/demo/barcodes.html`
- **Accesos demo** y los **4 Hero SKUs**.

> **Nota:** Si el túnel tardó más de 30s y aparece como `pending`, podés obtener la URL sin reiniciar nada con:
> ```bash
> ./scripts/devops/demo.sh tunnel
> ```

---

### Paso 1.2 — Preparar la hoja de códigos de barras (`docs/demo/barcodes.html`)

Abrí [`docs/demo/barcodes.html`](barcodes.html) en tu navegador (funciona **100% offline**, sin CDNs):
- **Opción recomendada (presencial):** imprimila en papel A4 antes de la reunión. El escaneo sobre papel evita reflejos de pantalla y resulta mucho más natural frente al cliente.
- **Opción sin impresora:** dejala abierta en una pestaña separada o en un monitor secundario con brillo medio-alto.

| SKU | Código EAN-13 | Producto | Familia / IVA | Stock teórico | Escenario en vivo |
| :--- | :--- | :--- | :--- | :---: | :--- |
| **`DEMO-001`** | `7790001000019` | Ibuprofeno 600mg x 20 comp | Medicamentos (`0%`) | `20` | Lotes FEFO (`VENCIDO -45d` y `PRÓXIMO +15d`) + **Baja / Merma** |
| **`DEMO-002`** | `7790001000026` | Amoxicilina 500mg x 16 comp | Medicamentos (`0%`) | `30` | **Conteo Exacto** (`30` → `Sin Acción`) |
| **`DEMO-003`** | `7790001000033` | Crema Hidratante Dermaglós 200g | Perfumería (`21%`) | `15` | **Alta / Ingreso** + cálculo de **IVA 21%** en reportes |
| **`DEMO-004`** | `7790001000040` | Protector Solar FPS 50 150ml | Cosmética (`21%`) | `0` | Alerta **Sin Stock** |

---

### Paso 1.3 — Dejar listo el teléfono ANTES de empezar

> **¿Por qué es obligatorio el túnel HTTPS?** Los navegadores móviles (Chrome en Android / Safari en iOS) bloquean el acceso a la cámara web (`getUserMedia`) sobre HTTP plano (`http://192.168.x.x:8080`). Al entrar por la URL `https://*.trycloudflare.com`, el navegador habilita la cámara de forma nativa.

1. En tu teléfono, abrí **Chrome** (Android) o **Safari** (iOS) y navegá a la URL del túnel:
   `https://<slug>.trycloudflare.com/login`
2. En la sección **Acceso rápido (demo)**, tocá **Auditor** (1 clic, sin escribir email ni contraseña).
3. Navegá a **Auditoría (`/audit`)**, tocá **Escanear Código** y **aceptá el permiso de cámara** del navegador.
4. Cerrá el modal de cámara (dejando el teléfono en `/audit` listo para usar). Así durante la demo no aparece ningún popup de permisos.

### Paso 1.4 — Dejar lista la notebook

1. Abrí `http://localhost:8080/login` en tu navegador (zoom `110%`–`125%` para buena lectura en pantalla o proyector).
2. Verificá que aparezcan los 3 botones de **Acceso rápido (demo)**: `Auditor`, `Supervisor`, `Administrador`.

---

## 2. Guión de la Demo en Vivo (~10 minutos)

### Acto 1 — El problema y la arquitectura segura (1–2 min · Notebook)

- **Qué contar:**
  - Las farmacias y depósitos pierden margen todos los meses por mermas no detectadas, lotes vencidos (FEFO) y diferencias entre el stock teórico del ERP y la estantería física.
  - **Confianza técnica:** Audit Global usa una arquitectura de 3 bases aisladas; en instalación on-premise se conecta al catálogo de la farmacia (`db_articles`) en modo **solo lectura (`SELECT`)**, sin alterar nunca las tablas de su ERP.

---

### Acto 2 — Piso de depósito y escaneo real con cámara (3–4 min · Teléfono + Notebook)

1. **En la notebook (`/login`):** tocá **Auditor** en *Acceso rápido (demo)*.
   - **Dashboard (`/dashboard`):** mostrá el avance operativo (`Auditados`, `Pendientes`, `Avance %`, `Sin Stock`). Destacá que **no aparece ningún costo ni monto en pesos**.
   - **Catálogo (`/catalog`):** buscá `DEMO-001` para mostrar:
     - Semáforo FEFO (`VENCIDO` en rojo y `PRÓXIMO` en ámbar).
     - Que la columna **Costo s/IVA** no existe para el rol Auditor (privacidad comercial estructural).

2. **Pasá al teléfono (ya logueado como `Auditor` en `/audit`):**
   - **Escaneo 1 — Merma / Baja (`DEMO-001`):**
     1. Tocá **Escanear Código** y apuntá la cámara al código de barras de `DEMO-001` (`7790001000019`) en la hoja.
     2. El sistema identifica automáticamente *Ibuprofeno 600mg x 20 comp* (stock teórico `20`).
     3. Ingresá un conteo físico menor al teórico (por ejemplo **`17`** para una merma de `-3`, o **`3`** para una merma de `-17` como indica la tarjeta).
     4. Mostrá cómo el sistema clasifica automáticamente el movimiento como **`Baja`** y exige una observación (ej. *"Cajas vencidas retiradas de estantería"*).
     5. Confirmá la auditoría.
   - **Escaneo 2 — Conteo Exacto (`DEMO-002`):**
     1. Escaneá `DEMO-002` (`7790001000026`, stock teórico `30`).
     2. Ingresá **`30`** → el sistema registra **`Sin Acción`** (stock validado sin diferencias).
   - **Escaneo 3 — Ingreso / Alta (`DEMO-003`):**
     1. Escaneá `DEMO-003` (`7790001000033`, *Crema Hidratante Dermaglós 200g*, Perfumería — IVA `21%`, stock teórico `15`).
     2. Ingresá un conteo mayor al teórico (por ejemplo **`18`** para `+3`, o **`33`** para `+18`).
     3. Mostrá la clasificación automática como **`Alta`** y confirmá.
   - *(Opcional)* **Escaneo 4 — Sin Stock (`DEMO-004`):** escaneá `7790001000040` para mostrar cómo el sistema detecta stock teórico `0`.

3. **Volvé a la notebook:** refrescá `/dashboard` para demostrar que los conteos hechos desde el teléfono impactaron **en tiempo real** en la plataforma.

---

### Acto 3 — Supervisión de sucursal (1–2 min · Notebook)

1. Cerrá sesión y en `/login` tocá **Supervisor** (1 clic).
2. Mostrá `/dashboard`: el supervisor ve en tiempo real el avance actualizado y las discrepancias en unidades (`Discrepancias Alta` y `Discrepancias Baja`) recién cargadas desde el teléfono.
3. Explicá que el supervisor coordina el piso, pero sigue sin acceso a costos de proveedor, reportes financieros (`/reports`) ni gestión de usuarios (`/users`).

---

### Acto 4 — Dirección financiera y gobierno (3 min · Notebook)

1. Cerrá sesión y en `/login` tocá **Administrador** (1 clic).
2. **Dashboard ejecutivo (`/dashboard`):** ahora se desbloquean las tarjetas financieras valorizadas (`Monto Valorizado Baja` y `Monto Valorizado Alta`).
3. **Catálogo con costos (`/catalog`):** ahora aparece la columna **Costo s/IVA** (`pcio_com_siva`).
4. **Reportes financieros (`/reports`):**
   - **Mermas:** mostrá el impacto valorizado de `DEMO-001` (*Medicamentos* → **IVA 0%**).
   - **Ingresos:** mostrá el impacto valorizado de `DEMO-003` (*Perfumería* → **IVA 21%**).
   - **Balance Diario:** mostrá la variación patrimonial neta ($\Delta \text{Patrimonial}$) y tocá **Exportar JSON** para demostrar portabilidad de datos.
5. **Gestión de usuarios (`/users`):** mostrá el listado de roles y señalá la protección **anti-auto-bloqueo / anti-auto-degradación** en la fila del administrador.

---

### Acto 5 — Cierre operativo (1 min · Opcional, si hay perfil técnico)

En tu terminal, mostrá estado y respaldo seguro con permisos `0600`:

```bash
./scripts/devops/demo.sh status
./scripts/devops/deploy.sh backup
```

---

## 3. Entre demos y al finalizar la jornada

### Reiniciar los datos entre una reunión y otra (~3 segundos)

No hace falta bajar contenedores ni recrear el túnel HTTPS (tu teléfono sigue conectado a la misma URL):

```bash
./scripts/devops/demo.sh reset
```

Esto limpia las auditorías de la demo anterior y vuelve a cargar los 500 artículos + los 4 Hero SKUs en estado **Pendiente**.

### Apagar todo al terminar el día (obligatorio)

```bash
./scripts/devops/demo.sh stop
```

Detiene todos los contenedores incluyendo `mariadb` y el túnel público (`quick-tunnel` / `cloudflared`), evitando dejar expuestos los botones de acceso rápido.

---

## 4. Plan B y solución rápida de problemas en vivo

| Problema | Solución rápida |
| :--- | :--- |
| **El teléfono no abre la cámara** | Confirmá que la URL empiece con `https://` (no `http://`). Verificá en la configuración del navegador que la cámara esté permitida para ese dominio. |
| **El escáner tarda en leer el código en pantalla** | Alejá el teléfono ~15–20 cm, bajá levemente el ángulo para evitar reflejos o usá la hoja impresa de `docs/demo/barcodes.html`. Como respaldo inmediato, podés escribir el EAN-13 (ej. `7790001000019`) o `DEMO-001` en el buscador manual de `/audit`. |
| **Se perdió o venció la URL del túnel** | Ejecutá `./scripts/devops/demo.sh tunnel` para obtener o reiniciar el túnel HTTPS sin perder los datos cargados. |
| **`demo.sh` rechaza arrancar por DB externa** | Es la guardia de seguridad (`DB_HOST != mariadb` o alguna `*_DATABASE_URL` definida en `.env` o en tu shell). Verificá que no tengas variables de un entorno real exportadas antes de correr la demo. |
| **Falla `--build` en `frontend-web` por aviso de seguridad de Next.js** | Revisá `specs/live-demo-automation/handoff.md` (§4–§5): si `next@16.4.3` dispara `SecurityFatalError` en `npm run build`, actualizá la versión de `next` antes de reconstruir la imagen web. |
