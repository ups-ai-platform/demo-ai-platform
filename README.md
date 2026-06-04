# Test Modelo LLM en la plataforma de IA de la UPS

> **Pre-requisito:** haber completado los pasos del rep [dgx-base-setup](https://github.com/ups-ai-platform/dgx-base-setup)
> (driver NVIDIA, Docker, NVIDIA Container Toolkit y almacenamiento montado en `/data`).

-
Practica de demostración y test de la infraestructura de IA de la UPS ejecutando una aplicación tipo GPT haciendo uso de un LLM pequeño solo para demostración.
---

## 1. La aplicación

**Mini-GPT Demo** es una aplicación de chat en consola (TUI — *Terminal User Interface*) que
permite conversar con un modelo de lenguaje pequeño ejecutándose **localmente** en la plataforma.
No usa ningún servicio externo ni conexión a internet para las respuestas.

El objetivo es demostrar que la infraestructura instalada según las instrucciones de [dgx-base-setup](https://github.com/ups-ai-platform/dgx-base-setup) funciona
correctamente: la GPU está disponible, Docker puede acceder a ella y un modelo de lenguaje puede
responder preguntas en tiempo real. 

![Interfaz](docs/tui-demo.png)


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
|  +-------------------------+         Red: 01_practica_demo-gpt_default               |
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
- **Red:** al ejecutarse con `--network 01_practica_demo-gpt_default` se une a la misma red que `ollama` y puede resolver el hostname `ollama` directamente mediante el DNS interno de Docker.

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

## 3. Despliegue — Paso a paso

---

### Paso 1 — Preparar el directorio de trabajo

Los archivos de esta práctica se organizan dentro de `dgx-workspace`, que será el espacio
de trabajo para todas las prácticas de la plataforma.

```bash
mkdir -p ~/dgx-workspace
cd ~/dgx-workspace
```

**¿Qué acaba de hacer?**
Se creó la carpeta raíz de trabajo en el home del usuario del equipo. El flag `-p` evita
error si la carpeta ya existe.

Confirmar que está en el lugar correcto:

```bash
pwd
```

Deberías ver algo como `/home/usuario/dgx-workspace`.

---

### Paso 2 — Descargar el repositorio de la práctica

El código de la práctica está en GitHub. Lo descargas con `git clone` directamente en la
carpeta `01_practica_demo-gpt`:

```bash
git clone https://github.com/ups-ai-platform/demo-ai-platform.git \
  --branch master \
  --single-branch \
  --no-tags \
  01_practica_demo-gpt
```

**¿Qué hace cada parte de este comando?**

| Parte | Significado |
|---|---|
| `git clone <url>` | Descarga el repositorio desde GitHub |
| `--branch master` | Solo descarga la rama `master`, donde está esta práctica |
| `--single-branch` | No descarga las otras ramas (ahorra espacio y tiempo) |
| `--no-tags` | No descarga etiquetas de versiones |
| `01_practica_demo-gpt` | Nombre local de la carpeta que se crea |

Git mostrará el progreso de la descarga y terminará con un mensaje similar a:

```text
Cloning into '01_practica_demo-gpt'...
remote: Enumerating objects: 8, done.
remote: Total 8 (delta 0), reused 8 (delta 0)
Receiving objects: 100% (8/8), done.
```

Entrar a la carpeta de esta práctica:

```bash
cd 01_practica_demo-gpt
```

Observar el contenido descargado:

```bash
ls -la
```

Los archivos principales son:

| Archivo / Carpeta | Descripción |
|---|---|
| `README.md` | Esta guía de la práctica |
| `docker-compose.yml` | Define los servicios Docker (Ollama + descarga del modelo) |
| `app/` | Contiene el código de la aplicación TUI y su Dockerfile |
| `.git/` | Carpeta interna de Git (no se modifica) |

---

### Paso 3 — Levantar Ollama (el motor del modelo)

Este es el primer paso donde la GPU entra en juego. `docker compose up` lee el archivo
`docker-compose.yml` e inicia dos contenedores: **ollama** (el servidor del modelo) y
**model-loader** (que descarga TinyLlama automáticamente).

```bash
docker compose up -d
```

El flag `-d` (detached) los inicia en segundo plano para que puedas seguir usando la terminal.

**Primera ejecución — dos descargas en secuencia**

La primera vez que corres este comando, Docker necesita descargar dos cosas antes de poder
iniciar cualquier contenedor:

| Descarga | Tamaño aprox. | Descripción |
|---|---|---|
| Imagen `ollama/ollama:latest` | ~2.7 GB | El servidor de modelos Ollama |
| Imagen `curlimages/curl:latest` | ~10 MB | Utilidad para la descarga del modelo |

Verá en pantalla el progreso en tiempo real. Durante la descarga:

```text
[+] up 5/7
 ⠇ Image ollama/ollama:latest [████████░░░░] 1.193GB / 2.748GB Pulling   615.9s
 ✔ Image curlimages/curl:latest                                  Pulled    40.4s
```

El símbolo `⠇` indica descarga en progreso. El símbolo `✔` indica que esa imagen ya terminó.
**Tenga paciencia** — la imagen de Ollama pesa ~2.7 GB y puede tardar varios minutos dependiendo
de la conexión. No interrumpa el proceso.

Cuando todo esté listo el comando retorna al prompt y verá una salida como esta:

```text
[+] up 10/10
 ✔ Image ollama/ollama:latest           Pulled                  1765.1s
 ✔ Image curlimages/curl:latest         Pulled                    40.4s
 ✔ Network 01_practica_demo-gpt_default Created                    0.0s
 ✔ Container ollama-demo                Created                    0.4s
 ✔ Container model-loader               Created                    0.0s
```

Observe que Docker creó automáticamente la red `01_practica_demo-gpt_default` tomando
el nombre de la carpeta del proyecto. Esta red es la que permite que los contenedores
se comuniquen entre sí, y que la TUI encuentre a Ollama por su nombre de host.

**¿Qué está pasando internamente?**

1. Docker descarga las imágenes necesarias (solo la primera vez).
2. Crea la red interna `01_practica_demo-gpt_default`.
3. Inicia el contenedor `ollama` con acceso a la GPU (bloque `deploy.resources` del compose).
4. Inicia `model-loader`, que espera a que Ollama esté listo y luego descarga TinyLlama (~640 MB).

> ⚠️ **Importante:** no ejecutes ningún comando adicional hasta que la descarga de imágenes
> termine en la terminal anterior. Mientras veas el progreso `Pulling...`, los contenedores
> todavía no existen. Si intentas ver los logs antes de tiempo verás este error:
>
> ```text
> Error response from daemon: No such container: model-loader
> ```
>
> Eso no es un fallo — simplemente significa que Docker aún está descargando. Espera a que
> la primera terminal muestre `✔` en todas las líneas y regrese al prompt.

Cuando `docker compose up -d` haya terminado, verificar que los contenedores arrancaron:

```bash
docker ps
```

Debería ver `ollama-demo` con estado `Up`.

**Verificar el log del model-loader:**

```bash
docker logs model-loader
```

Una salida correcta se ve así:

```text
Esperando que Ollama inicie...
Descargando tinyllama (~640 MB)...
Modelo listo.
```

> ⚠️ **Si ves errores como `{"error":"missing request body"}` o `sh: -d: not found`:**
> el contenedor `model-loader` tuvo un problema al ejecutar el comando de descarga.
> El modelo **no se descargó automáticamente**. Ejecute este comando para descargarlo
> manualmente:
>
> ```bash
> docker exec ollama-demo ollama pull tinyllama
> ```
>
> Verá el progreso capa por capa — el archivo principal pesa ~637 MB:
>
> ```text
> pulling manifest
> pulling 2af3b81862c6: 100% ▕██████████████████▏ 637 MB
> pulling af0ddbdaaa26: 100% ▕██████████████████▏   70 B
> pulling c8472cd9daed: 100% ▕██████████████████▏   31 B
> pulling fa956ab37b8c: 100% ▕██████████████████▏   98 B
> pulling 6331358be52a: 100% ▕██████████████████▏  483 B
> verifying sha256 digest
> writing manifest
> success
> ```
>
> Cuando aparezca `success` el modelo está listo. Continúe con el siguiente paso.

**Verificar que Ollama responde con la GPU:**

```bash
curl http://localhost:11434/api/tags
```

Recibirá una respuesta JSON con el modelo disponible. Esto confirma que Ollama está activo
y accesible desde el host en el puerto `11434`.

```bash
docker exec ollama-demo nvidia-smi
```

Este comando ejecuta `nvidia-smi` **dentro** del contenedor Ollama. Si ve la información
de la GPU, el NVIDIA Container Toolkit (Paso 3 de dgx-base-setup) está funcionando
correctamente: Docker puede ver la GPU del host.

---

### Paso 4 — Construir la imagen Docker del chat

Ahora construya la imagen de la aplicación TUI a partir del `Dockerfile` en `./app`.
Este proceso instala Python y las dependencias dentro de la imagen.

```bash
docker build -t mini-gpt-demo ./app
```

**¿Qué hace `docker build`?**

Docker lee el `Dockerfile` y construye la imagen en capas numeradas. Cada capa se
cachea, por lo que reconstrucciones futuras son mucho más rápidas. Verás una salida
similar a esta (el proceso tarda ~54 segundos la primera vez):

```text
[+] Building 54.0s (10/10) FINISHED
 => [1/5] FROM docker.io/library/python:3.12-slim   35.1s  <- descarga imagen base
 => [2/5] WORKDIR /app                               0.1s  <- crea carpeta de trabajo
 => [3/5] COPY requirements.txt .                    0.1s  <- copia dependencias
 => [4/5] RUN pip install -r requirements.txt       15.4s  <- instala textual y httpx
 => [5/5] COPY main.py .                             0.0s  <- copia la aplicación
 => exporting to image                               0.3s  <- empaqueta la imagen
 => naming to docker.io/library/mini-gpt-demo        0.0s  <- asigna el nombre
```

Lo que hace cada paso del Dockerfile:

| Paso | Instrucción | Qué hace |
|---|---|---|
| 1 | `FROM python:3.12-slim` | Parte de una imagen mínima de Python (~45 MB) |
| 2 | `WORKDIR /app` | Define `/app` como directorio de trabajo dentro del contenedor |
| 3 | `COPY requirements.txt` | Copia el archivo de dependencias |
| 4 | `RUN pip install` | Instala `textual` (TUI) y `httpx` (cliente HTTP) |
| 5 | `COPY main.py` | Copia el código de la aplicación |

Cuando termine, verifique que la imagen fue creada:

```bash
docker images mini-gpt-demo
```

Verá el nombre, la etiqueta `latest` y el tamaño de la imagen.

---

### Paso 5 — Ejecutar el chat y verificar el sistema completo

Este es el paso de verificación final. Ejecutas la TUI en un contenedor interactivo
conectado a Ollama. Si todo responde correctamente, el equipo está funcionando bien.

```bash
docker run -it --rm \
  --network 01_practica_demo-gpt_default \
  -e OLLAMA_URL=http://ollama:11434 \
  mini-gpt-demo
```

**¿Qué significa cada flag?**

| Flag | Significado |
|---|---|
| `-it` | Modo interactivo con terminal (`-i` = stdin abierto, `-t` = terminal TTY) |
| `--rm` | Elimina el contenedor automáticamente al salir (no deja residuos) |
| `--network 01_practica_demo-gpt_default` | Se une a la red donde está Ollama |
| `-e OLLAMA_URL=...` | Variable de entorno que indica dónde encontrar Ollama |

Al ejecutar el comando verás la interfaz de chat en tu terminal:

![Mini-GPT TUI funcionando en el equipo Gigabyte](docs/tui-demo.png)

Escribe una pregunta de prueba y presiona `Enter`. Por ejemplo:

```text
Hola, ¿qué es NVIDIA?
```

Observa cómo la respuesta aparece **palabra a palabra** en tiempo real, igual que ChatGPT.
La barra inferior debe mostrar `ollama: conectado` — eso confirma que la comunicación
entre contenedores por la red Docker está funcionando.

```text
Tú > Hola que es NVIDIA?

tinyllama > Hola que es NVIDIA, un fabricante de computadoras gráficas
y de procesadores de cálculo para computadora profesional y científica,
basado en Santa Clara (California), Estados Unidos.
```

Esto confirma que:

- ✅ El contenedor `chat-tui` se comunica con `ollama` a través de la red Docker interna.
- ✅ Ollama está procesando el prompt con el modelo cargado en la GPU.
- ✅ El streaming funciona: cada fragmento de texto llega en cuanto se genera.
- ✅ **El equipo Gigabyte está operativo de extremo a extremo.**

Para salir de la TUI: `Ctrl+C`.

---

### Paso 6 — Apagar los servicios

Al terminar la práctica, detenga los contenedores para liberar recursos (especialmente la GPU):

```bash
docker compose down
```

**¿Qué pasa con los datos?**

Los pesos del modelo (~640 MB) se guardan en la carpeta `./data/models/` dentro del
repositorio. Esta carpeta está montada en `/root/.ollama` dentro del contenedor Ollama
gracias al volumen definido en `docker-compose.yml`:

```yaml
volumes:
  - ./data/models:/root/.ollama
```

La próxima vez que ejecute `docker compose up`, Ollama encontrará los modelos ahí y
**no los volverá a descargar**. Puedes verificarlo:

```bash
ls -lh data/models/models/manifests/registry.ollama.ai/library/
```

Deberías ver la carpeta `tinyllama` con los archivos del modelo.

---

## Resumen de lo verificado

Al completar esta práctica confirmaste que los 4 pasos de instalación funcionan correctamente:

| Componente verificado | Cómo se verificó |
|---|---|
| **Driver NVIDIA (Paso 1)** | `nvidia-smi` dentro del contenedor Ollama mostró la GPU |
| **Docker Engine (Paso 2)** | `docker compose up` y `docker build` ejecutaron sin errores |
| **NVIDIA Container Toolkit (Paso 3)** | Ollama accedió a la GPU (inferencia del modelo funcionó) |
| **Almacenamiento (Paso 4)** | Los pesos del modelo se guardaron en `./data/models/` dentro del repositorio |

---

## Exploración adicional

Si quieres seguir explorando, puedes probar con un modelo de mayor calidad:

```bash
# Descargar un modelo más capaz (requiere ~1.3 GB libres)
docker exec ollama-demo ollama pull llama3.2:1b

# Iniciar el chat con ese modelo
docker run -it --rm \
  --network 01_practica_demo-gpt_default \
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
01_practica_demo-gpt/
├── README.md               <- esta guia
├── docker-compose.yml      <- define Ollama con GPU y la descarga del modelo
├── docs/
│   └── tui-demo.png        <- captura de pantalla de la TUI funcionando
├── data/
│   └── models/             <- pesos del modelo (se crean al primer arranque)
└── app/
    ├── main.py             <- aplicacion TUI con streaming hacia Ollama
    ├── requirements.txt    <- dependencias: textual, httpx
    └── Dockerfile          <- receta para construir la imagen del chat
```
