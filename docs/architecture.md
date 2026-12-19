# Архитектура

В документе представлена архитектура информационной системы планирования и учёта технических работ в ИТ-инфраструктуре (Maintenance Planner). Для описания архитектуры используется модель C4, для представления структуры предметной области и взаимодействия компонентов системы — UML. Диаграммы подготовлены с использованием Mermaid.

## Контекст системы (C4, уровень 1)

На диаграмме представлены основные пользователи системы Maintenance Planner и её взаимодействие с внешней системой планирования. Координатор планирует технические работы и назначает исполнителей, согласующий принимает решения по допуску работ к выполнению, инженер фиксирует начало и результаты выполнения. Внешняя система планирования рассматривается как потребитель HTTP API, получающий сведения об окнах обслуживания и технических работах.
```mermaid
C4Context
    Person(coordinator, "Координатор", "Планирует окна обслуживания, создаёт работы и назначает исполнителей.")
    Person(approver, "Согласующий", "Рассматривает, согласовывает или отклоняет технические работы.")
    Person(engineer, "Инженер", "Выполняет назначенные работы и фиксирует результаты.")

    System_Ext(external, "Внешняя система планирования", "Потенциальный потребитель сведений об окнах обслуживания и технических работах.")
    System(planner, "Maintenance Planner", "Информационная система планирования и учёта технических работ в ИТ-инфраструктуре.")

    Rel(coordinator, planner, "Планирует работы", "HTTP, JSON")
    Rel(approver, planner, "Принимает решение", "HTTP, JSON")
    Rel(engineer, planner, "Фиксирует выполнение", "HTTP, JSON")
    Rel(external, planner, "Читает данные", "HTTP, JSON")

    UpdateElementStyle(external, $bgColor="#6B7280", $fontColor="#FFFFFF", $borderColor="#6B7280")
    UpdateElementStyle(external, $bgColor="#4B5563", $fontColor="#FFFFFF", $borderColor="#4B5563")

    UpdateRelStyle(coordinator, planner, $textColor="#808080", $lineColor="#999999", $offsetX="-115", $offsetY="2")
    UpdateRelStyle(approver, planner, $textColor="#808080", $lineColor="#999999", $offsetX="5", $offsetY="-8")
    UpdateRelStyle(engineer, planner, $textColor="#808080", $lineColor="#999999", $offsetX="25", $offsetY="2")
    UpdateRelStyle(external, planner, $textColor="#808080", $lineColor="#999999", $offsetX="-45", $offsetY="-30")

    UpdateLayoutConfig($c4ShapeInRow="3")

```

На диаграмме представлены основные пользователи системы Maintenance Planner и её взаимодействие с потенциальной внешней системой планирования. Координатор отвечает за планирование технических работ и назначение исполнителей, согласующий принимает решения о допуске работ к выполнению, инженер выполняет назначенные работы и фиксирует их результаты. Внешняя система планирования рассматривается как потребитель HTTP API, взаимодействие с которым в рамках проекта проверяется с использованием тестового клиента.

## Контейнеры (C4, уровень 2)

Диаграмма раскрывает внутреннюю структуру системы, назначение её контейнеров, используемые технологии и способы взаимодействия между ними.

```mermaid
C4Container
    Person(coordinator, "Координатор", "Планирует окна обслуживания, создаёт работы и назначает исполнителей.")
    Person(approver, "Согласующий", "Рассматривает, согласовывает или отклоняет технические работы.")
    Person(engineer, "Инженер", "Выполняет назначенные работы и фиксирует результаты.")

    System_Ext(external, "Внешняя система планирования", "Потенциальный потребитель сведений об окнах обслуживания и технических работах.")

    System_Boundary(planner, "Maintenance Planner") {
        Container(api, "Серверное приложение", "Python 3.14, FastAPI, SQLAlchemy", "Обрабатывает HTTP-запросы и обеспечивает выполнение бизнес-правил.")
        ContainerDb(db, "База данных", "SQLite / PostgreSQL", "Хранит сведения об ИТ-системах, сотрудниках, окнах обслуживания, работах, согласованиях и истории статусов.")
    }

    Rel(coordinator, api, "Планирует работы", "HTTP, JSON")
    Rel(approver, api, "Принимает решение", "HTTP, JSON")
    Rel(engineer, api, "Фиксирует выполнение", "HTTP, JSON")
    Rel(external, api, "Читает данные", "HTTP, JSON")
    Rel(api, db, "Чтение и запись", "SQL")

    UpdateElementStyle(external, $bgColor="#4B5563", $fontColor="#FFFFFF", $borderColor="#4B5563")
    UpdateElementStyle(planner, $fontColor="#808080", $borderColor="#999999")
    UpdateElementStyle(api, $bgColor="#2563A6", $fontColor="#FFFFFF", $borderColor="#1D4F85")
    UpdateElementStyle(db, $bgColor="#2563A6", $fontColor="#FFFFFF", $borderColor="#1D4F85")
    
    UpdateRelStyle(coordinator, api, $textColor="#808080", $lineColor="#999999", $offsetX="-115", $offsetY="-40")
    UpdateRelStyle(approver, api, $textColor="#808080", $lineColor="#999999", $offsetX="-80", $offsetY="-40")
    UpdateRelStyle(engineer, api, $textColor="#808080", $lineColor="#999999", $offsetX="-70", $offsetY="-20")
    UpdateRelStyle(external, api, $textColor="#808080", $lineColor="#999999", $offsetX="-50", $offsetY="-5")
    UpdateRelStyle(api, db, $textColor="#808080", $lineColor="#999999", $offsetX="-45", $offsetY="-30")

    UpdateLayoutConfig($c4ShapeInRow="4", $c4BoundaryInRow="1")
```

Система Maintenance Planner представлена серверным приложением и базой данных. Серверное приложение предоставляет HTTP API, обеспечивает выполнение бизнес-правил и взаимодействие с хранилищем данных. Для локального хранения используется SQLite, совместимость с PostgreSQL проверяется в рамках CI.

## Диаграмма классов предметной области

Диаграмма описывает структуру предметной области, атрибуты и методы основных сущностей, кратности связей между ними и абстракцию управления состояниями технической работы.

```mermaid
classDiagram
    direction TB

    class ITSystem {
        +int id
        +str code
        +str name
    }

    class Employee {
        +int id
        +str name
        +EmployeeRole role
    }

    class MaintenanceWindow {
        +int id
        +int system_id
        +datetime start_at
        +datetime end_at
        +contains(at) bool
        +overlaps(other) bool
    }

    class MaintenanceTask {
        +int id
        +int window_id
        -str title
        -Optional~int~ engineer_id
        -MaintenanceTaskState _state
        -Optional~datetime~ started_at
        -Optional~datetime~ finished_at
        -Optional~str~ result_description
        +get_status() TaskStatus
        +rename(title) None
        +assign_engineer(engineer) None
        +submit_for_approval() None
        +approve() None
        +reject(reason) None
        +return_for_revision(reason) None
        +start(engineer, window, at) None
        +finish(engineer, success, description, at) None
    }

    class Approval {
        +int id
        +int task_id
        +int approver_id
        +ApprovalDecision decision
        +Optional~str~ reason
        +datetime decided_at
    }

    class StatusHistory {
        +int id
        +int task_id
        +int employee_id
        +TaskStatus previous_status
        +TaskStatus new_status
        +datetime changed_at
    }

    class EmployeeRole {
        <<enumeration>>
        COORDINATOR
        APPROVER
        ENGINEER
    }

    class TaskStatus {
        <<enumeration>>
        DRAFT
        PENDING_APPROVAL
        APPROVED
        REJECTED
        IN_PROGRESS
        COMPLETED
        FAILED
    }

    class ApprovalDecision {
        <<enumeration>>
        APPROVED
        REJECTED
        RETURNED
    }

    class MaintenanceTaskState {
        <<interface>>
        +get_status() TaskStatus
        +rename(task, title) None
        +assign_engineer(task, engineer) None
        +submit_for_approval(task) None
        +approve(task) None
        +reject(task, reason) None
        +return_for_revision(task, reason) None
        +start(task, engineer, window, at) None
        +finish(task, engineer, success, description, at) None
    }

    ITSystem "1" -- "0..*" MaintenanceWindow : окна обслуживания
    MaintenanceWindow "1" -- "0..*" MaintenanceTask : технические работы
    Employee "0..1" -- "0..*" MaintenanceTask : исполнитель
    MaintenanceTask "1" -- "0..*" Approval : история согласования
    Employee "1" -- "0..*" Approval : согласующий
    MaintenanceTask "1" -- "0..*" StatusHistory : история статусов
    Employee "1" -- "0..*" StatusHistory : автор изменения
    MaintenanceTask --> "1" MaintenanceTaskState : делегирует поведение

    Employee ..> EmployeeRole
    MaintenanceTaskState ..> TaskStatus
    MaintenanceTask ..> TaskStatus
    StatusHistory ..> TaskStatus
    Approval ..> ApprovalDecision
```

На диаграмме представлены основные сущности предметной области, их атрибуты, методы и связи. Технические работы относятся к окнам обслуживания конкретных ИТ-систем, а повторное направление на согласование допускается после возврата работы на доработку с сохранением ранее принятых решений. Для управления поведением технической работы в зависимости от её текущего статуса выбран паттерн State, структура реализации которого рассмотрена в [описании паттернов](patterns.md).

## Диаграмма последовательности ключевого сценария

В качестве ключевого сценария выбран процесс принятия решения по технической работе (US-06), поскольку он позволяет продемонстрировать взаимодействие архитектурных слоёв системы и применение паттерна State для управления жизненным циклом работы.

```mermaid
sequenceDiagram
    actor Approver as Согласующий
    participant API as HTTP API
    participant Service as ApprovalService
    participant UOW as UnitOfWork
    participant Task as MaintenanceTask
    participant State as MaintenanceTaskState

    Approver->>API: Передать решение по работе
    API->>Service: Принять решение (task_id, employee_id, decision, reason)
    Service->>UOW: Начать транзакцию
    Service->>UOW: Получить сотрудника и техническую работу
    UOW-->>Service: Сотрудник и работа с текущим состоянием

    alt Работа или сотрудник не найдены, либо роль недопустима
        Service->>UOW: Откатить транзакцию
        Service-->>API: Ошибка сценария
        API-->>Approver: Сообщение об ошибке
    else Сотрудник и работа найдены, роль допустима
        Service->>Task: get_status()
        Task-->>Service: Исходный статус

        alt Решение APPROVED
            Service->>Task: approve()
            Task->>State: approve(task)
        else Решение REJECTED
            Service->>Task: reject(reason)
            Task->>State: reject(task, reason)
        else Решение RETURNED
            Service->>Task: return_for_revision(reason)
            Task->>State: return_for_revision(task, reason)
        end

        Note over Task,State: Текущее состояние проверяет<br/>допустимость операции.<br/>При успехе изменяет состояние работы.
        State-->>Task: Успех или доменная ошибка
        Task-->>Service: Успех или доменная ошибка

        alt Нарушены бизнес-правила
            Service->>UOW: Откатить транзакцию
            Service-->>API: Доменная ошибка
            API-->>Approver: Сообщение об ошибке
        else Решение принято
            Service->>Task: get_status()
            Task-->>Service: Новый статус
            Service->>Service: Сформировать Approval и StatusHistory
            Service->>UOW: Сохранить работу, решение и историю
            Service->>UOW: Зафиксировать транзакцию
            UOW-->>Service: Результат сохранения
            alt Сохранение подтверждено
                Service-->>API: Решение и новый статус
                API-->>Approver: Результат согласования
            else Ошибка сохранения
                Service->>UOW: Откатить незавершённую транзакцию
                Service-->>API: Ошибка сохранения
                API-->>Approver: Сообщение об ошибке
            end
        end
    end
```

На диаграмме представлен сценарий принятия решения по технической работе (US-06), включая согласование, отклонение и возврат на доработку. Доменная сущность делегирует проверку допустимости операции объекту текущего состояния, а прикладной сервис формирует записи о принятом решении и изменении статуса. Сохранение связанных изменений выполняется в рамках одной транзакции, при нарушении бизнес-правил изменения не сохраняются.

## Архитектурный стиль

Для реализации Maintenance Planner выбран модульный монолит со слоистой организацией серверного приложения. Бизнес-правила сосредоточены в доменном слое, прикладные сервисы организуют выполнение пользовательских сценариев, инфраструктурные адаптеры обеспечивают доступ к данным, а слой HTTP API предоставляет интерфейс взаимодействия с системой. Доменный слой не зависит от используемых фреймворков и конкретного способа хранения данных.

Для доступа к данным используются репозитории и Unit of Work, позволяющие отделить бизнес-логику от инфраструктуры и согласованно сохранять связанные изменения. Поведение технической работы в зависимости от её текущего статуса определяется паттерном State.

Выбранный подход позволяет сохранить простоту развёртывания приложения и обеспечить изолированное тестирование бизнес-правил. При этом требуется соблюдать границы слоёв и поддерживать контракты между ними. Независимое развёртывание отдельных функциональных частей и высокая доступность не предусмотрены в первой версии системы.

## Решения

Основные архитектурные решения, рассмотренные альтернативы и последствия их принятия описаны в [ADR](adr/):

- [0001 — Выбор архитектурного стиля системы](adr/0001-architecture-style.md).
- [0002 — Организация доступа к данным](adr/0002-data-access.md).
- [0003 — Управление жизненным циклом технической работы](adr/0003-maintenance-workflow.md).


## Уточнение по результатам ЛР4

Контейнерная архитектура C4 реализована в модульном монолите. Точка сборки находится в `app.api.main.create_app()`. В ней создаются SQLAlchemy Engine, фабрика сессий и FastAPI-приложение, а также регистрируются маршруты и обработчики ошибок. При завершении жизненного цикла приложения Engine освобождает пул соединений. По умолчанию основной адаптер работает с файловой SQLite-базой.

Маршрутизатор получает `MaintenanceFacade` через зависимость `get_maintenance_facade()`. Прикладные сервисы используют `UnitOfWorkFactory` и контракты репозиториев. Для SQLAlchemy реализованы `SqlAlchemyUnitOfWorkFactory` и `SqlRepositoryFactory`, для тестирования бизнес-логики сохранено хранилище `InMemoryStorage`. Точка сборки определяет выбор реализации, при этом доменные классы не импортируют FastAPI или SQLAlchemy.

Диаграммы классов и последовательности выше отражают архитектурные решения ЛР1. При реализации и рефакторинге уточнены внутренние сигнатуры методов и порядок формирования объектов. В частности, после ЛР3 внутренний метод состояния завершения работы принимает объект параметров `TaskCompletion`, а решение согласующего формируется до применения перехода. HTTP API принимает время операции как часть входной команды и передаёт его прикладному сценарию. Реальные связи таблиц, путь HTTP-запроса, контракты ресурсов и проверенные ограничения подробно представлены в [описании API и базы данных](api.md).
