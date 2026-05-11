# ─── Stage 1: Build Java ───────────────────────────────────────
FROM maven:3.9.6-eclipse-temurin-21 AS java-builder
WORKDIR /app
COPY pom.xml ./pom.xml
COPY asr-api/pom.xml ./asr-api/pom.xml
COPY temporal-worker/pom.xml ./temporal-worker/pom.xml
COPY temporal-worker/src ./temporal-worker/src
RUN mvn dependency:go-offline -q -pl temporal-worker -am
RUN mvn clean package -DskipTests -q -pl temporal-worker -am

# ─── Stage 2: Final Image ──────────────────────────────────────
FROM eclipse-temurin:21-jre-jammy

RUN apt-get update && apt-get install -y \
    python3 \
    python3-pip \
    python3-venv \
    ffmpeg \
    && ln -s /usr/bin/python3 /usr/bin/python \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY --from=java-builder /app/temporal-worker/target/*.jar app.jar
COPY temporal-worker/python ./python

RUN python3 -m venv python/venv

RUN python/venv/bin/pip install --no-cache-dir -r python/requirements.txt

RUN mkdir -p /tmp/temporal-asr-poc

EXPOSE 8082
ENTRYPOINT ["java", "-jar", "app.jar"]