# 🚨 Exchange Operations Monitoring Platform

Система мониторинга статусов deposit/withdraw на криптовалютных биржах с поддержкой multi-exchange adapters, snapshot tracking, anti-flapping logic и Telegram-уведомлениями.

---

# 📌 Описание проекта

Exchange Operations Monitoring Platform — это monitoring infrastructure tool, предназначенный для отслеживания изменений статусов депозитов и выводов средств на различных криптовалютных биржах.

Проект интегрируется с API нескольких exchanges, получает operational snapshots, нормализует данные в единый internal format, сравнивает изменения состояний и отправляет уведомления при обнаружении изменений.

Система ориентирована на:

* exchange operations monitoring;
* deposit/withdraw status tracking;
* infrastructure alerting;
* operational monitoring automation;
* exchange network availability tracking.

Проект использует snapshot-based monitoring architecture с anti-flapping защитой, persistent event history и scalable exchange adapter system.

---

# 🎯 Цель проекта

Проект создавался как практический инструмент для:

* мониторинга deposit/withdraw статусов;
* отслеживания network availability;
* автоматизации operational alerting;
* построения multi-exchange monitoring infrastructure;
* анализа изменений exchange operational status;
* уменьшения ручного контроля exchange operations.

Также проект демонстрирует:

* scalable adapters architecture;
* normalization layer design;
* anti-flapping monitoring logic;
* snapshot persistence;
* event-driven monitoring;
* operational alerting infrastructure.

---

# ⚙️ Основной функционал

* 🌐 Multi-exchange monitoring
* 📡 Monitoring deposit/withdraw statuses
* 🔄 Snapshot-based state tracking
* ⚖️ Cross-exchange normalization layer
* 🛡 Anti-flapping alert protection
* ⏱ Confirmation-based monitoring
* 💾 Persistent SQLite storage
* 📊 Event history tracking
* 🔔 Telegram operational alerts
* 👤 User subscription management
* ⚙️ Configurable polling intervals
* 📁 Delivery logging infrastructure
* 🔄 Exchange adapter abstraction
* 📉 Delta-based change detection

---

# 🏗 Архитектура проекта

Проект построен по layered architecture принципу и разделён на независимые monitoring layers:

```bash
dw_monitor/
│
├── adapters/         # Exchange integrations layer
├── anti.py           # Anti-flapping logic
├── normalize.py      # Cross-exchange normalization
├── db.py             # Persistence layer
├── log.py            # Logging infrastructure
│
├── main.py           # Core monitoring orchestration
├── config.json       # Monitoring configuration
└── secrets.json      # Secrets and credentials
```

---

# 📂 Основные модули

## adapters/

Слой exchange integrations.

Реализована scalable adapter architecture с unified interface для различных бирж.

### Поддерживаемые биржи:

* OKX
* Bybit
* KuCoin
* Bitget
* CoinEx
* MEXC
* BingX
* Kraken
* HTX
* BitMart
* LBank
* Gate
* XT

### Возможности adapters:

* exchange-specific API integrations;
* snapshot retrieval;
* network status parsing;
* scalable abstraction layer;
* unified monitoring interface.

---

## normalize.py

Cross-exchange normalization layer.

Реализованы:

* unified internal snapshot format;
* network aliases normalization;
* status standardization;
* exchange-independent monitoring logic.

Normalization layer позволяет унифицировать:

* разные naming conventions;
* различные network aliases;
* inconsistent exchange statuses.

---

## anti.py

Anti-flapping и anti-spam monitoring layer.

Реализованы:

* confirmation-based alerting;
* cooldown protection;
* event fingerprinting;
* duplicate suppression;
* false-positive reduction.

Система предотвращает spam alerts при нестабильных API ответах и временных exchange-side изменениях.

---

## db.py

Persistence layer.

Используется SQLite database с:

* snapshots persistence;
* events history;
* dispatch tracking;
* users storage;
* monitoring tracks.

Реализованы:

* WAL mode;
* relational integrity;
* atomic updates;
* structured event history.

---

## main.py

Core monitoring orchestration engine.

Реализованы:

* polling scheduler;
* snapshot comparison;
* delta detection;
* delivery orchestration;
* Telegram management UI;
* track lifecycle management.

---

# 🛠 Технологический стек

* Python
* REST API
* SQLite
* Telegram Bot API
* Snapshot-based monitoring
* Anti-flapping monitoring logic
* Multi-exchange integrations
* Structured logging
* Event-driven monitoring
* Adapter-based architecture

---

# 🚀 Установка и запуск

## 1. Клонирование репозитория

```bash
git clone <repository_url>
cd dw_monitor
```

## 2. Установка зависимостей

```bash
pip install -r requirements.txt
```

## 3. Настройка конфигурации

Отредактируйте:

```bash
config.json
```

Настройте:

* polling intervals;
* monitoring settings;
* exchange configurations;
* anti-spam settings;
* alert thresholds.

---

## 4. Настройка Telegram

Отредактируйте:

```bash
secrets.json
```

Пример:

```json
{
  "telegram_token": "YOUR_TOKEN"
}
```

---

## 5. Запуск проекта

```bash
python main.py
```

---

# 📊 Какие задачи решает проект

Проект помогает:

* отслеживать operational status changes на биржах;
* мониторить доступность депозитов и выводов;
* автоматически уведомлять о изменениях;
* уменьшать ручной мониторинг exchange infrastructure;
* отслеживать network availability;
* фиксировать historical operational events.

---

# 🔥 Технические особенности

## Multi-Exchange Adapter Architecture

Проект использует scalable adapter system с unified monitoring interface.

## Snapshot-Based Monitoring

Система сохраняет snapshots и сравнивает изменения состояния вместо простого polling.

## Cross-Exchange Normalization

Реализована normalization layer для унификации различных exchange APIs.

## Anti-Flapping Protection

Используется confirmation-based monitoring и cooldown logic для уменьшения false-positive alerts.

## Persistent Event History

Сохраняется история:

* snapshots;
* operational events;
* dispatch logs;
* monitoring state.

## Telegram Operational UI

Поддерживается:

* monitoring tracks;
* subscriptions;
* interval management;
* exchange selection;
* alert delivery.

---

# ⚠️ Ограничения

На текущем этапе проект:

* использует polling вместо websocket monitoring;
* не содержит admin dashboard;
* не использует distributed workers;
* не поддерживает RBAC/roles;
* не содержит metrics/analytics UI;
* не использует async adapter execution.

---

# 🔧 Возможные улучшения

* WebSocket monitoring
* Async adapter execution
* Admin dashboard
* Distributed workers
* Metrics & observability
* Alert severity levels
* Historical analytics UI
* Multi-user roles system
* Docker deployment
* High-availability architecture
* REST API
* Prometheus/Grafana integration

# 🚨 Exchange Operations Monitoring Platform

A monitoring infrastructure tool for tracking deposit/withdraw statuses across cryptocurrency exchanges with multi-exchange adapters, snapshot tracking, anti-flapping logic, and Telegram alerts.

---

# 📌 Project Description

Exchange Operations Monitoring Platform is a monitoring infrastructure tool designed to track operational deposit and withdrawal status changes across multiple cryptocurrency exchanges.

The project integrates with exchange APIs, retrieves operational snapshots, normalizes exchange-specific data into a unified internal format, compares state changes, and sends alerts whenever operational changes are detected.

The system is focused on:

* exchange operations monitoring;
* deposit/withdraw status tracking;
* infrastructure alerting;
* operational monitoring automation;
* exchange network availability tracking.

The project uses a snapshot-based monitoring architecture with anti-flapping protection, persistent event history, and a scalable exchange adapter system.

---

# 🎯 Project Goal

This project was created as a practical tool for:

* monitoring deposit/withdraw statuses;
* tracking network availability;
* automating operational alerting;
* building multi-exchange monitoring infrastructure;
* analyzing exchange operational status changes;
* reducing manual operational monitoring.

The project also demonstrates:

* scalable adapter architecture;
* normalization layer design;
* anti-flapping monitoring logic;
* snapshot persistence;
* event-driven monitoring;
* operational alerting infrastructure.

---

# ⚙️ Core Features

* 🌐 Multi-exchange monitoring
* 📡 Deposit/withdraw status tracking
* 🔄 Snapshot-based state tracking
* ⚖️ Cross-exchange normalization layer
* 🛡 Anti-flapping alert protection
* ⏱ Confirmation-based monitoring
* 💾 Persistent SQLite storage
* 📊 Event history tracking
* 🔔 Telegram operational alerts
* 👤 User subscription management
* ⚙️ Configurable polling intervals
* 📁 Delivery logging infrastructure
* 🔄 Exchange adapter abstraction
* 📉 Delta-based change detection

---

# 🏗 Project Architecture

The project follows a layered architecture with separated monitoring layers:

```bash
dw_monitor/
│
├── adapters/         # Exchange integrations layer
├── anti.py           # Anti-flapping logic
├── normalize.py      # Cross-exchange normalization
├── db.py             # Persistence layer
├── log.py            # Logging infrastructure
│
├── main.py           # Core monitoring orchestration
├── config.json       # Monitoring configuration
└── secrets.json      # Secrets and credentials
```

---

# 📂 Main Modules

## adapters/

Exchange integrations layer.

A scalable adapter architecture with a unified interface for multiple exchanges is implemented.

### Supported exchanges:

* OKX
* Bybit
* KuCoin
* Bitget
* CoinEx
* MEXC
* BingX
* Kraken
* HTX
* BitMart
* LBank
* Gate
* XT

### Adapter features:

* exchange-specific API integrations;
* snapshot retrieval;
* network status parsing;
* scalable abstraction layer;
* unified monitoring interface.

---

## normalize.py

Cross-exchange normalization layer.

Implemented features:

* unified internal snapshot format;
* network aliases normalization;
* status standardization;
* exchange-independent monitoring logic.

The normalization layer unifies:

* different naming conventions;
* various network aliases;
* inconsistent exchange statuses.

---

## anti.py

Anti-flapping and anti-spam monitoring layer.

Implemented features:

* confirmation-based alerting;
* cooldown protection;
* event fingerprinting;
* duplicate suppression;
* false-positive reduction.

The system prevents spam alerts caused by unstable API responses and temporary exchange-side fluctuations.

---

## db.py

Persistence layer.

SQLite database is used with:

* snapshots persistence;
* events history;
* dispatch tracking;
* users storage;
* monitoring tracks.

Implemented features:

* WAL mode;
* relational integrity;
* atomic updates;
* structured event history.

---

## main.py

Core monitoring orchestration engine.

Implemented features:

* polling scheduler;
* snapshot comparison;
* delta detection;
* delivery orchestration;
* Telegram management UI;
* track lifecycle management.

---

# 🛠 Tech Stack

* Python
* REST API
* SQLite
* Telegram Bot API
* Snapshot-based monitoring
* Anti-flapping monitoring logic
* Multi-exchange integrations
* Structured logging
* Event-driven monitoring
* Adapter-based architecture

---

# 🚀 Installation & Usage

## 1. Clone repository

```bash
git clone <repository_url>
cd dw_monitor
```

## 2. Install dependencies

```bash
pip install -r requirements.txt
```

## 3. Configure project

Edit:

```bash
config.json
```

Configure:

* polling intervals;
* monitoring settings;
* exchange configurations;
* anti-spam settings;
* alert thresholds.

---

## 4. Configure Telegram

Edit:

```bash
secrets.json
```

Example:

```json
{
  "telegram_token": "YOUR_TOKEN"
}
```

---

## 5. Run the project

```bash
python main.py
```

---

# 📊 Problems Solved by the Project

This project helps:

* monitor operational exchange status changes;
* track deposit and withdrawal availability;
* automatically notify about operational changes;
* reduce manual exchange infrastructure monitoring;
* track network availability;
* maintain historical operational event records.

---

# 🔥 Technical Highlights

## Multi-Exchange Adapter Architecture

The project uses a scalable adapter system with a unified monitoring interface.

## Snapshot-Based Monitoring

The system stores snapshots and compares state changes instead of relying on simple polling.

## Cross-Exchange Normalization

A normalization layer is implemented to unify different exchange APIs.

## Anti-Flapping Protection

Confirmation-based monitoring and cooldown logic are used to reduce false-positive alerts.

## Persistent Event History

The system stores:

* snapshots;
* operational events;
* dispatch logs;
* monitoring state.

## Telegram Operational UI

Supported features:

* monitoring tracks;
* subscriptions;
* interval management;
* exchange selection;
* alert delivery.

---

# ⚠️ Current Limitations

At its current stage, the project:

* uses polling instead of websocket monitoring;
* does not include an admin dashboard;
* does not use distributed wor
