# Antonyms Context Cache

This project is a Python application that provides a caching service for "antonyms contexts". It uses Redis Stack as a high-performance JSON document store, with indexing and search capabilities provided by RediSearch. The entire application is containerized using Docker for consistent and reproducible deployment.

## Features

  * [cite\_start]**Asynchronous Client**: A Python `asyncio` client for non-blocking interaction with the Redis database[cite: 3].
  * [cite\_start]**Structured Data Storage**: Caches data as JSON documents using RedisJSON[cite: 3].
  * [cite\_start]**Indexed and Searchable**: Creates a RediSearch index for efficient querying of cached data by fields like `main_word`[cite: 4].
  * [cite\_start]**Containerized**: Fully containerized with Docker and Docker Compose for rapid setup and environment consistency[cite: 3, 5].
  * [cite\_start]**Data Persistence**: Redis data is persisted across container restarts using a named Docker volume[cite: 5].

## Tech Stack

  * [cite\_start]**Backend**: Python 3.12 [cite: 3]
  * [cite\_start]**Database**: Redis Stack 7.2.0 (includes RedisJSON, RediSearch) [cite: 5]
  * [cite\_start]**Containerization**: Docker & Docker Compose [cite: 3, 5]
  * **Python Libraries**:
      * [cite\_start]`redis` (for async Redis communication) [cite: 8]
      * [cite\_start]`python-dotenv` (for environment variable management) [cite: 8]
      * [cite\_start]`pytz` (for timezone-aware datetimes) [cite: 8]

## Prerequisites

Before you begin, ensure you have the following installed on your system:

  * Docker
  * Docker Compose (typically included with Docker Desktop)

## Getting Started

### 1\. Environment Configuration

[cite\_start]The project uses a `.env` file to configure the Redis connection endpoint[cite: 2]. The provided file is already configured for the Docker Compose network:

**.env**

```env
REDIS_ENDPOINT=redis://redis:6379
```

### 2\. Build and Run the Application

Build the Docker images and start the application and Redis services using Docker Compose.

```bash
docker-compose up --build
```

This command will:

1.  [cite\_start]Pull the specified Redis Stack image from Docker Hub[cite: 5].
2.  [cite\_start]Build the Docker image for the Python application based on the `Dockerfile`[cite: 3].
3.  Start both the `app` and `redis` containers.
4.  [cite\_start]The `app` container will wait until the `redis` container is healthy before starting[cite: 5].

## Usage

[cite\_start]When the application starts, the `main.py` script is executed[cite: 7]. This script:

1.  Initializes a connection to the Redis database.
2.  [cite\_start]Ensures the RediSearch index for `antonyms_context` exists[cite: 4].
3.  Checks if a sample context for the word "egoísta" exists. If not, it creates it.
4.  Prints all found contexts for "egoísta" to the console.

### Viewing Data in RedisInsight

The Redis Stack container exposes RedisInsight, a web-based UI for managing your database. You can access it in your browser at:

**`http://127.0.0.1:8001`**

Connect to the Redis instance at `redis:6379` to browse keys, view the JSON documents, and run queries against your search index.

### Stopping the Application

To stop the services, press `Ctrl+C` in the terminal where compose is running, or run the following command from another terminal:

```bash
# Stops and removes containers but preserves the redis-data volume
docker-compose down
```

## Project Structure

```
.
[cite_start]├── .dockerignore       # Specifies files to exclude from the Docker build context [cite: 1]
[cite_start]├── .env                # Environment variables for the application [cite: 2]
├── .gitignore          # Specifies files for Git to ignore
[cite_start]├── client.py           # Contains the AntonymsContextDb class for Redis interaction [cite: 3]
[cite_start]├── configuration.py    # Logic for creating the RediSearch index [cite: 4]
[cite_start]├── docker-compose.yml  # Defines and orchestrates the app and redis services [cite: 5]
[cite_start]├── Dockerfile          # Defines the Python application's Docker image [cite: 6]
[cite_start]├── helpers.py          # Utility functions for database operations and datetimes [cite: 7]
├── main.py             # Main entry point for the application
├── models.py           # Data models and factory functions for creating documents
[cite_start]└── requirements.txt    # Python project dependencies [cite: 8]
```


## Restore redis backup
1.
```
docker compose exec redis redis-cli SAVE
```

2.
```
docker compose exec redis redis-cli DBSIZE
```

3.
```
docker compose exec redis redis-cli CONFIG GET dir
```

4.
```
docker compose exec redis redis-cli CONFIG GET dbfilename
```

5.
```
docker compose cp ./redis-backup.rdb redis:3333333/4444444.rdb
```


# To build the image to DockerHub (locally)
```
docker buildx build -t machwheel/antonyms_game:production . 
```


# To publish the image to DockerHub (locally)
```
docker push machwheel/antonyms_game:production
```