# Архив исследований

Эти материалы фиксируют ход работы. Действующие ограничения определяют [B03](../requirements/system-requirements.md) и [журнал решений](../decisions.md). Расчётные примеры ранних версий могут противоречить более поздним данным. Расхождение требует проверки по первичному источнику.

Даты и торговые предложения из реестра наличия, инструкции передачи, локальные журналы и повторяющиеся вводные исключены. R35, R36 и R40 сведены к инженерным выводам. Старые обозначения сохранены для трассировки. CSV этой серии используют разделитель с кодом U+003B.

## Изменения требований

| Исследование | Данные и тесты |
|---|---|
| [A01 · Дополнение требований: высоковольтные разряды и два выхода питания](A01-high-voltage-discharge-and-dual-output.md) | — |
| [B03 · перерасчёт токов и архитектурные изменения](B03-current-and-architecture-delta.md) | [current-thermal-sensitivity](B03-current-thermal-sensitivity.csv) |

## Контроллер, ячейки и измерения

| Исследование | Данные и тесты |
|---|---|
| [R01 · PAC25140: технический анализ и аудит библиотеки](R01-PAC25140-analysis.md) | [PAC25140-pin-audit](R01-PAC25140-pin-audit.csv) |
| [R02 · PAC25140EVK: исследование референсной платформы](R02-PAC25140-reference-design.md) | — |
| [R03 · Универсальная BMS на 10–20S](R03-PAC25140-universal-cell-count.md) | — |
| [R04 · ETA3000D2I: характеристики, выводы и однотипный балансировочный канал](R04-ETA3000D2I-analysis.md) | [ETA3000D2I-pin-audit](R04-ETA3000D2I-pin-audit.csv) |
| [R05 · Масштабирование ETA3000D2I на универсальную BMS 10–20S](R05-ETA3000-cascade-universal.md) | — |
| [R06 · Управляемое отключение EN в многоячеечной BMS](R06-ETA3000-enable-control.md) | — |
| [R07 · Питание PAC25140 и периферии](R07-PAC25140-power-supply.md) | [buck-sensitivity](R07-buck-sensitivity.csv) |
| [R08 · Измерение напряжений групп](R08-PAC25140-cell-voltage-sense.md) | — |
| [R09 · Измерение тока и шунт](R09-PAC25140-current-sense-shunt.md) | [shunt-sensitivity](R09-shunt-sensitivity.csv) |
| [R10 · Температурный контроль](R10-PAC25140-temperature-sensing.md) | [NTC-transfer](R10-NTC-transfer.csv) |

## Коммутация, защита и тепловой режим

| Исследование | Данные и тесты |
|---|---|
| [R11 · Силовая коммутация BMS](R11-power-switch-topology.md) | — |
| [R12 · Подбор MOSFET и расчёт проводимости](R12-power-MOSFET-selection.md) | [MOSFET-loss-sensitivity](R12-MOSFET-loss-sensitivity.csv) |
| [R13 · Управление параллельными MOSFET](R13-PAC25140-parallel-gate-drive.md) | [gate-load-sensitivity](R13-gate-load-sensitivity.csv) |
| [R14 · Предзаряд DC-link](R14-precharge-design.md) | [precharge-sensitivity](R14-precharge-sensitivity.csv) |
| [R15 · Переходные процессы и перенапряжения](R15-transient-overvoltage-protection.md) | [inductive-transient-sensitivity](R15-inductive-transient-sensitivity.csv) |
| [R16 · Независимая аварийная защита](R16-independent-fault-protection.md) | [fault-current-sensitivity](R16-fault-current-sensitivity.csv) |
| [R17 · Обвязка ETA3000D2I и повторяемый 2S-блок](R17-ETA3000-passive-components.md) | [balancer-BOM-candidates](R17-balancer-BOM-candidates.csv) · [inductor-ripple-sensitivity](R17-inductor-ripple-sensitivity.csv) |
| [R18 · Интерфейсы, GPIO и распределение аналоговых входов PAC25140](R18-PAC25140-communication-interfaces.md) | [pin-allocation](R18-pin-allocation.csv) |
| [R19 · Тепловой бюджет и оценка температуры силовой части](R19-thermal-loss-budget.md) | [junction-temperature-sensitivity](R19-junction-temperature-sensitivity.csv) · [thermal-budget-sensitivity](R19-thermal-budget-sensitivity.csv) |
| [R20 · Концепция водяного охлаждения и тепловой интерфейс](R20-liquid-cooling-concept.md) | [coolant-flow-sensitivity](R20-coolant-flow-sensitivity.csv) · [TIM-bulk-sensitivity](R20-TIM-bulk-sensitivity.csv) |

## Проводники, помехи и надёжность

| Исследование | Данные и тесты |
|---|---|
| [R21 · Заземление и исключение обхода шунта](R21-grounding-and-shunt-bypass.md) | [shunt-bypass-sensitivity](R21-shunt-bypass-sensitivity.csv) |
| [R22 · Электромагнитная совместимость и экранирование](R22-emc-and-shielding.md) | — |
| [R23 · Высокотоковые соединения](R23-high-current-interconnections.md) | [contact-loss-sensitivity](R23-contact-loss-sensitivity.csv) · [copper-path-sensitivity](R23-copper-path-sensitivity.csv) |
| [R24 · Энергопотребление и хранение (с A01)](R24-energy-budget-and-storage.md) | [AUX-power-sensitivity](R24-AUX-power-sensitivity.csv) · [storage-sensitivity](R24-storage-sensitivity.csv) |
| [R25 · Предварительная FMEA BMS/PDU](R25-system-FMEA.md) | [FMEA-register](R25-FMEA-register.csv) |
| [R26 · PCB, компоновка и правила проектирования с A01](R26-PCB-layout-and-design-rules.md) | [IO-delta](R26-IO-delta.csv) · [netclass-and-layout-matrix](R26-netclass-and-layout-matrix.csv) |

## Программные модели

| Исследование | Данные и тесты |
|---|---|
| [R27 · SDK, отладка и воспроизводимая сборка](R27-PAC25140-SDK-and-toolchain.md) | — |
| [R28 · Архитектура прошивки BMS/PDU](R28-firmware-architecture.md) | [task-budget](R28-task-budget.csv) |
| [R29 · Автоматы состояний BMS/PDU](R29-BMS-PDU-state-machines.md) | [arbiter-model](R29-arbiter-model.py) · [state-transition-matrix](R29-state-transition-matrix.csv) |
| [R30 · Алгоритмы защит и приоритеты](R30-protection-algorithms.md) | [fault-action-matrix](R30-fault-action-matrix.csv) · [verification-cases](R30-verification-cases.csv) |
| [R31 · SoC и SoH LiFePO4](R31-SOC-and-SOH-estimation.md) | [R34-host-model](R31-R34-host-model.py) · [SOC-offset-sensitivity](R31-SOC-offset-sensitivity.csv) |
| [R32 · Управление активной балансировкой](R32-active-balancing-control.md) | [R34-verification-cases](R32-R34-verification-cases.csv) |
| [R33 · Диагностика, CAN и журнал событий](R33-diagnostics-and-telemetry.md) | [CAN-telemetry-draft](R33-CAN-telemetry-draft.csv) |
| [R34 · Универсальная конфигурация прошивки 10–20S](R34-universal-firmware-configuration.md) | [cell-config-matrix](R34-cell-config-matrix.csv) |

## Состав и проверка

| Исследование | Данные и тесты |
|---|---|
| [R35 · Сводная спецификация кандидатов](R35-BOM-consolidation.md) | — |
| [R36 · Закупочная доступность](R36-procurement.md) | — |
| [R37 · Требования к схемотехнике и передаче в KiCad](R37-schematic-requirements.md) | [requirements-traceability](R37-requirements-traceability.csv) |
| [R38 · План верификации](R38-verification-method.md) | [acceptance-test-matrix](R38-acceptance-test-matrix.csv) |
| [R39 · Комплексный аудит и приоритет решений](R39-consistency-audit.md) | [blocker-register](R39-blocker-register.csv) · [consistency-review](R39-consistency-review.csv) |
| [R40 · Передача во вторую очередь](R40-handoff.md) | — |

## Совместная работа ветвей и контракты

| Исследование | Данные и тесты |
|---|---|
| [R41 · 10–20S2P без перепайки: конфигурационный жгут](R41-universal-hardware-configuration.md) | [harness-map](R41-harness-map.csv) |
| [R42 · Силовой тракт MOTOR + опциональный AUX](R42-revised-power-stage.md) | [full-path-loss-sensitivity](R42-full-path-loss-sensitivity.csv) · [shunt-comparison](R42-shunt-comparison.csv) |
| [R43 · Селективность и EMC AUX](R43-AUX-selectivity-and-EMC.md) | [AUX-filter-sensitivity](R43-AUX-filter-sensitivity.csv) · [common-sag-sensitivity](R43-common-sag-sensitivity.csv) |
| [R44 · Зарядный тракт CC/CV, MOTOR OFF, AUX ON](R44-charge-port-and-current-routing.md) | [charge-current-sensitivity](R44-charge-current-sensitivity.csv) |
| [R45 · Оптимизация BMS/PDU, одна PCB](R45-integrated-architecture-and-variants.md) | [host-policy](R45-host-policy.py) · [topology-loss-comparison](R45-topology-loss-comparison.csv) |
| [R46 · Один повторяемый канал ETA3000D2I](R46-ETA3000-channel-connections.md) | [ETA3000-channel-net-contract](R46-ETA3000-channel-net-contract.csv) · [ISET-sensitivity](R46-ISET-sensitivity.csv) |
| [R47 · PAC25140: обязательная обвязка и границы схемы](R47-PAC25140-core-connections.md) | [PAC25140-passive-contract](R47-PAC25140-passive-contract.csv) · [PAC25140-pin-contract](R47-PAC25140-pin-contract.csv) · [power-component-sensitivity](R47-power-component-sensitivity.csv) |
| [R48 · Аппаратная коммутация CHG/DSG, MOTOR/AUX/CHARGE](R48-hardware-gate-control.md) | [driver-pin-contract](R48-driver-pin-contract.csv) · [gate-budget](R48-gate-budget.csv) · [hardware-permissions](R48-hardware-permissions.csv) · [R50-host-contract](R48-R50-host-contract.py) |
| [R49 · Контракт жгута для 10–20S2P без перепайки](R49-configurable-harness-contract.md) | [contact-sensitivity](R49-contact-sensitivity.csv) · [harness-contract](R49-harness-contract.csv) · [id-code](R49-id-code.csv) |
| [R50 · Переработанная карта GPIO, аналоговых входов и расширения](R50-revised-GPIO-and-analog-budget.md) | [GPIO-allocation](R50-GPIO-allocation.csv) · [peripheral-channel-map](R50-peripheral-channel-map.csv) |
| [R51 · Согласование схемотехнических блоков, ревизия B03](R51-integrated-schematic-contract.md) | [balancer-expanded-contract](R51-balancer-expanded-contract.csv) · [BOM-variants](R51-BOM-variants.csv) · [host-interlock-check](R51-host-interlock-check.py) · [interblock-interface-matrix](R51-interblock-interface-matrix.csv) · [internal-power-sensitivity](R51-internal-power-sensitivity.csv) · [PAC25140-integrated-pin-map](R51-PAC25140-integrated-pin-map.csv) |
