# Paso 5 — Probar un modelo LLM en la plataforma

> **Pre-requisito:** haber completado los pasos 1–4 del documento `despliegue-fase1.md`
> (driver NVIDIA, Docker, NVIDIA Container Toolkit y almacenamiento montado en `/data`).

---

## 1. La aplicación

### ¿Qué es?

**Mini-GPT Demo** es una aplicación de chat en consola (TUI — *Terminal User Interface*) que
permite conversar con un modelo de lenguaje pequeño ejecutándose **localmente** en la plataforma.
No usa ningún servicio externo ni conexión a internet para las respuestas.

El objetivo es demostrar que la infraestructura instalada en los pasos anteriores funciona
correctamente: la GPU está disponible, Docker puede acceder a ella y un modelo de lenguaje puede
responder preguntas en tiempo real.

```text
┌─ Mini-GPT Demo — AI Platform UPS ──────────────── 14:32 ─┐
│                                                           │
│  ┌ historial ──────────────────────────────────────────┐ │
│  │                                                     │ │
│  │  Tu >  Que es el NVIDIA Container Toolkit?          │ │
│  │                                                     │ │
│  │  tinyllama >  Es el puente entre Docker y el        │ │
│  │  driver NVIDIA del host, permite que los            │ │
│  │  contenedores accedan a la GPU...                   │ │
│  └─────────────────────────────────────────────────────┘ │
│                                                           │
│  [ Escribe tu pregunta y presiona Enter...            ]   │
│  modelo: tinyllama  |  ollama: conectado  |  Ctrl+C salir │
└───────────────────────────────────────────────────────────┘
```

### Tecnologías usadas

| Componente | Tecnología | Por qué |
|---|---|---|
| Interfaz de consola | [Textual](https://textual.textualize.io/) | Framework Python para TUI modernas: paneles, scroll, eventos, colores |
| Cliente HTTP | [httpx](https://www.python-httpx.org/) | Llamadas HTTP asíncronas con soporte de streaming |
| Motor LLM | [Ollama](https://ollama.com/) | Servidor local que carga modelos y expone una API REST sencilla |
| Modelo | TinyLlama 1.1B | Modelo pequeño (~640 MB), suficiente para la demo sin requerir mucha VRAM |
| Contenedor | Python 3.12-slim | Imagen base ligera para empaquetar la TUI |

### Cómo funciona

La TUI tiene tres zonas:

- **Panel de historial** — muestra los mensajes del usuario (azul) y las respuestas del modelo (morado). Es scrollable.
- **Campo de entrada** — línea de texto en la parte inferior donde el estudiante escribe su pregunta.
- **Barra de estado** — indica el modelo activo y si Ollama está conectado.

Al presionar `Enter`, la aplicación envía el prompt a Ollama usando la API `/api/generate` con
`stream: true`. Ollama responde con un flujo de tokens (palabras) que la TUI va insertando en el
panel en tiempo real, de la misma forma que ChatGPT.

```text
Estudiante escribe y presiona Enter
           |
           v
     Textual (TUI)
           |
           |  POST /api/generate
           |  { model, prompt, stream: true }
           v
         Ollama
           |  genera tokens uno a uno
           |  devuelve cada token en el stream
           v
     Textual recibe tokens
           |  actualiza el panel en tiempo real
           v
  Estudiante ve la respuesta aparecer
```

### Atajos de teclado

| Tecla | Acción |
|-------|--------|
| `Enter` | Enviar mensaje |
| `Ctrl+L` | Limpiar historial |
| `Ctrl+C` | Salir |

---

## 2. Infraestructura del sistema distribuido

La solución está compuesta por **dos contenedores Docker** que se comunican a través de una red
interna creada automáticamente por Docker Compose.

### Diagrama

```text
+--- Host Ubuntu 24.04 (DGX / Gigabyte) -----------------------------------------+
|                                                                                  |
|   Terminal del estudiante                                                        |
|        |                                                                         |
|        |  docker run -it                                                         |
|        v                                                                         |
|  +-------------------------+         Red: demo-ai-platform_default               |
|  |  Contenedor: chat-tui   |                                                     |
|  |  ---------------------  |  POST /api/generate (stream)   +--------------+    |
|  |  Python 3.12            | ==============================> |   ollama     |    |
|  |  Textual (TUI)          | <============================== |              |    |
|  |  httpx                  |  tokens en tiempo real          |  puerto 11434|    |
|  +-------------------------+                                 +------+-------+    |
|                                                                     |            |
|                                                          NVIDIA Container        |
|                                                          Toolkit (Paso 3)        |
|                                                                     |            |
|                                                               +-----v------+     |
|                                                               |  GPU NVIDIA|     |
|                                                               +------------+     |
|                                                                                  |
|   ./data/models/  <----  pesos de TinyLlama (640 MB, persistentes)              |
+----------------------------------------------------------------------------------+
```

### Contenedores definidos en `docker-compose.yml`

#### `ollama` — motor de inferencia

- **Imagen:** `ollama/ollama:latest`
- **Puerto expuesto:** `11434` (API REST)
- **Volumen:** `./data/models` montado en `/root/.ollama` — los pesos del modelo se guardan en el host para no descargarse en cada reinicio.
- **GPU:** accede a la GPU del host a través del NVIDIA Container Toolkit instalado en el Paso 3. Sin ese toolkit, el bloque `deploy.resources` no funcionaría.

#### `model-loader` — descarga inicial del modelo

- **Imagen:** `curlimages/curl` (imagen mínima con `curl`)
- **Comportamiento:** se ejecuta una sola vez al primer `docker compose up`, espera que Ollama inicie y llama a `/api/pull` para descargar TinyLlama. Después termina.
- **Propósito:** automatizar la descarga para que el estudiante no tenga que ejecutar comandos extra.

#### `chat-tui` — la aplicación (se construye aparte)

- **Imagen:** se construye localmente con `docker build -t mini-gpt-demo ./app`
- **Por qué no está en `docker-compose.yml`:** es una TUI interactiva que necesita una terminal real (`docker run -it`). Los servicios de Compose corren en background sin terminal asignada.
- **Red:** al ejecutarse con `--network demo-ai-platform_default` se une a la misma red que `ollama` y puede resolver el hostname `ollama` directamente mediante el DNS interno de Docker.

### Comunicación entre contenedores

```text
chat-tui  ---------------------------------->  ollama
          HTTP POST http://ollama:11434/api/generate
          (hostname "ollama" resuelto por DNS de Docker)

          <----------------------------------
          stream de JSON, un token por linea:
            {"response": "Es",      "done": false}
            {"response": " el",     "done": false}
            {"response": " puente", "done": false}
            {"response": ".",       "done": true }
```

---

## 3. Práctica — Paso a paso

> Esta práctica tiene como objetivo verificar que el equipo Gigabyte quedó correctamente
> configurado en los pasos 1–4. Al terminar habrás confirmado que la GPU, Docker y el
> almacenamiento funcionan de extremo a extremo ejecutando un modelo de lenguaje real.

---

### Paso 1 — Preparar el directorio de trabajo

Los archivos de esta práctica se organizan dentro de `dgx-workspace`, que será el espacio
de trabajo para todas las prácticas de la plataforma.

```bash
mkdir -p ~/dgx-workspace
cd ~/dgx-workspace
```

**¿Qué acabas de hacer?**
Creaste (o entraste a) la carpeta raíz de trabajo en tu home de usuario. El flag `-p` evita
error si la carpeta ya existe.

Confirma que estás en el lugar correcto:

```bash
pwd
```

Deberías ver algo como `/home/tuusuario/dgx-workspace`.

---

### Paso 2 — Descargar el repositorio de la práctica

El código de la práctica está en GitHub. Lo descargas con `git clone` directamente en la
carpeta `01_practica_demo`:

```bash
git clone https://github.com/AppDis/test.git \
  --branch claude \
  --single-branch \
  --no-tags \
  01_practica_demo
```

**¿Qué hace cada parte de este comando?**

| Parte | Significado |
|---|---|
| `git clone <url>` | Descarga el repositorio desde GitHub |
| `--branch claude` | Solo descarga la rama `claude`, donde está esta práctica |
| `--single-branch` | No descarga las otras ramas (ahorra espacio y tiempo) |
| `--no-tags` | No descarga etiquetas de versiones |
| `01_practica_demo` | Nombre local de la carpeta que se crea |

Entra a la carpeta de esta práctica:

```bash
cd 01_practica_demo/fase1-ups/ai-platform/demo-ai-platform
```

Observa el contenido descargado:

```bash
ls -la
```

Deberías ver los archivos: `docker-compose.yml`, `run.sh`, `app/`, `README.md`.

---

### Paso 3 — Levantar Ollama (el motor del modelo)

Este es el primer paso donde la GPU entra en juego. `docker compose up` lee el archivo
`docker-compose.yml` e inicia dos contenedores: **ollama** (el servidor del modelo) y
**model-loader** (que descarga TinyLlama automáticamente).

```bash
docker compose up -d
```

El flag `-d` (detached) los inicia en segundo plano para que puedas seguir usando la terminal.

**¿Qué está pasando internamente?**

1. Docker crea la red interna `demo-ai-platform_default`.
2. Inicia el contenedor `ollama` con acceso a la GPU (bloque `deploy.resources` del compose).
3. Inicia `model-loader`, que espera a que Ollama esté listo y luego descarga TinyLlama.

Verifica que los contenedores arrancaron:

```bash
docker ps
```

Deberías ver `ollama-demo` con estado `Up`.

**Seguir la descarga del modelo** (primera vez ~640 MB, puede tomar varios minutos):

```bash
docker logs -f model-loader
```

Observa cómo el contenedor `model-loader` se comunica con Ollama por la red interna. Cuando
veas la línea `Modelo listo.` presiona `Ctrl+C` para salir de los logs y continuar.

**Verificar que Ollama responde con la GPU:**

```bash
curl http://localhost:11434/api/tags
```

Recibirás una respuesta JSON con el modelo disponible. Esto confirma que Ollama está activo
y accesible desde el host en el puerto `11434`.

```bash
docker exec ollama-demo nvidia-smi
```

Este comando ejecuta `nvidia-smi` **dentro** del contenedor Ollama. Si ves la información
de la GPU, el NVIDIA Container Toolkit (Paso 3 de la instalación) está funcionando
correctamente: Docker puede ver la GPU del host.

---

### Paso 4 — Construir la imagen Docker del chat

Ahora construyes la imagen de la aplicación TUI a partir del `Dockerfile` en `./app`.
Este proceso instala Python y las dependencias dentro de la imagen.

```bash
docker build -t mini-gpt-demo ./app
```

**¿Qué hace `docker build`?**

Docker lee el `Dockerfile` línea por línea y construye una imagen en capas:

1. Parte de `python:3.12-slim` (imagen base mínima de Python).
2. Copia `requirements.txt` e instala `textual` y `httpx`.
3. Copia `main.py` (la aplicación TUI).
4. Define el comando de arranque: `python main.py`.

Cuando termine, verifica que la imagen fue creada:

```bash
docker images mini-gpt-demo
```

Verás el nombre, la etiqueta `latest` y el tamaño de la imagen (~200 MB).

---

### Paso 5 — Ejecutar el chat y verificar el sistema completo

Este es el paso de verificación final. Ejecutas la TUI en un contenedor interactivo
conectado a Ollama. Si todo responde correctamente, el equipo está funcionando bien.

```bash
docker run -it --rm \
  --network demo-ai-platform_default \
  -e OLLAMA_URL=http://ollama:11434 \
  mini-gpt-demo
```

**¿Qué significa cada flag?**

| Flag | Significado |
|---|---|
| `-it` | Modo interactivo con terminal (`-i` = stdin abierto, `-t` = terminal TTY) |
| `--rm` | Elimina el contenedor automáticamente al salir (no deja residuos) |
| `--network demo-ai-platform_default` | Se une a la red donde está Ollama |
| `-e OLLAMA_URL=...` | Variable de entorno que indica dónde encontrar Ollama |

Aparecerá la interfaz de chat. Escribe una pregunta de prueba y presiona `Enter`:

```text
¿Qué es el NVIDIA Container Toolkit?
```

Observa cómo la respuesta aparece **token a token** en tiempo real. Esto confirma que:

- El contenedor `chat-tui` se comunica con `ollama` por la red Docker interna.
- Ollama está procesando el prompt con el modelo cargado en la GPU.
- El streaming funciona: cada fragmento de texto llega en cuanto se genera.

Para salir de la TUI: `Ctrl+C`.

---

### Paso 6 — Apagar los servicios

Al terminar la práctica, detén los contenedores para liberar recursos (especialmente la GPU):

```bash
docker compose down
```

**¿Qué pasa con los datos?**

Los pesos del modelo (~640 MB) quedaron guardados en `./data/models/`. La próxima vez
que ejecutes `docker compose up`, Ollama los encontrará ahí y **no los volverá a descargar**.
Esto es gracias al volumen definido en `docker-compose.yml`.

Puedes verificarlo:

```bash
ls -lh data/models/
```

---

## Resumen de lo verificado

Al completar esta práctica confirmaste que los 4 pasos de instalación funcionan correctamente:

| Componente verificado | Cómo se verificó |
|---|---|
| **Driver NVIDIA (Paso 1)** | `nvidia-smi` dentro del contenedor Ollama mostró la GPU |
| **Docker Engine (Paso 2)** | `docker compose up` y `docker build` ejecutaron sin errores |
| **NVIDIA Container Toolkit (Paso 3)** | Ollama accedió a la GPU (inferencia del modelo funcionó) |
| **Almacenamiento (Paso 4)** | Los pesos del modelo se guardaron en `./data/models/` |

---

## Exploración adicional

Si quieres seguir explorando, puedes probar con un modelo de mayor calidad:

```bash
# Descargar un modelo más capaz (requiere ~1.3 GB libres)
docker exec ollama-demo ollama pull llama3.2:1b

# Iniciar el chat con ese modelo
docker run -it --rm \
  --network demo-ai-platform_default \
  -e OLLAMA_URL=http://ollama:11434 \
  -e MODEL_NAME=llama3.2:1b \
  mini-gpt-demo
```

| Modelo | Tamaño | Características |
|--------|--------|----------------|
| `tinyllama` | 640 MB | El más rápido, ideal para verificar que todo funciona |
| `llama3.2:1b` | 1.3 GB | Mejor comprensión y respuestas más coherentes |
| `phi3:mini` | 2.3 GB | Muy bueno en razonamiento y preguntas técnicas |

---

## Estructura del repositorio

```text
demo-ai-platform/
├── README.md               <- esta guia
├── run.sh                  <- atajo: build + docker run en un comando
├── docker-compose.yml      <- define Ollama con GPU y la descarga del modelo
├── app/
│   ├── main.py             <- aplicacion TUI con streaming hacia Ollama
│   ├── requirements.txt    <- dependencias: textual, httpx
│   └── Dockerfile          <- receta para construir la imagen del chat
└── data/
    └── models/             <- pesos del modelo (se crean al primer arranque)
```
