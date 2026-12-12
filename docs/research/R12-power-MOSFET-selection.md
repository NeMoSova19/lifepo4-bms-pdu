# R12 — Подбор MOSFET и расчёт проводимости

> Историческое исследование. Границы применения задаёт [B03](../requirements/system-requirements.md).

Дата: 12.12.2026. Статус: кандидаты, не BOM для закупки.

## Класс напряжения
Для 20S LiFePO4 73 В при 3,65 В/группу. Статический запас 100 В: 27 В; 150 В: 77 В; 200 В: 127 В. 150 В — предпочтительный исследовательский класс, не доказательство достаточного запаса. Проверить максимальные напряжения всех компонентов PAC25140, обратное подключение, индуктивность кабелей, выбросы, ограничители, напряжение шины и SOA. Даже при 150 В MOSFET нельзя допускать превышения лимитов контроллера.

## Кандидаты
| MPN | VDS В | Rds max @10V мОм | Другой уровень | Корпус | Статус |
|---|---:|---:|---|---|---|
| IAUTN15S6N025T |150|2.5|3.2 мОм @8 В, 50 А|TOLT|Основной для внешнего драйвера/верхнего охлаждения|
| IAUTN15S6N025 |150|2.5|уточнить|TOLL|Нижнее охлаждение|
| IRF150P221 |150|4.5|уточнить|TO-247|Альтернативный монтаж|
| PSMN2R3-100SSE |100|2.3|уточнить|LFPAK88|SOA-кандидат; напряжение ниже предпочтительного|
| BSC088N15LS5 |150|8.8|12 мОм @4.5 В|SuperSO8|Logic-level, прямой драйвер лишь после проверок|
| BSC105N15LS5 |150|10.5|14 мОм @4.5 В|SuperSO8|Logic-level, резерв|

IAUTN15S6N025TATMA1: datasheet Rev 1.0 14.05.2025, RthJC max 0.4 K/W, VGS abs ±20 V, Tj max 175°C, Qg typ/max 107/139 nC @10 V, Ciss typ/max 7610/9900 pF (VDS 75V). ID 245 A chip limited not system design rating; at Ta=100°C in specified board/heatsink arrangement 74 A. Upper pad tied to drain: electrically isolate from shared cold plate/chassis unless an expressly approved electrical design shows otherwise. RthJC is not total thermal resistance. Check footprint and mounting pressure in original drawings.

## Parametric model
Two equal banks each N, both fully on; equal sharing: Rpath=2*R25*k/N; P=I²*Rpath; Pdevice=(I/N)²*R25*k. R25 in ohms. k=1.6 illustrative (not guaranteed hot maximum); R25=2.5 mΩ at 10V. See [CSV](R12-MOSFET-loss-sensitivity.csv). At 150 A, 5+5: Rpath 1.6 mΩ, P=36 W, Pdevice=3.6 W, Idevice=30 A, voltage drop=240 mV. Shunt 0.25 mΩ contributes 5.625 W; subtotal 41.625 W; contacts and busbars additional. 6+6: 30 W + 5.625 W. At 120 A 5+5: 23.04 W +3.6 W. At 8 V use 3.2 mΩ reference instead (5+5, k=1.6 gives 46.08 W at 150 A). At 6.5–7 V no guaranteed Rds for primary candidate, cannot use these calculations to approve direct drive.

Logic-level BSC088N15LS5 comparison (12 mΩ @4.5V, same illustrative k): 10+10 at 150 A ->86.4 W; 16+16 ->54 W. This excludes gate drive, contacts, parasitics, thermal asymmetry. Do not select solely by chip-limited current. Device-to-device variation and transient current sharing, SOA, avalanche, diode heating, Rth and actual duty cycle must be assessed. R19–R23: coupled thermal/mechanical and copper design. Use DC and transient SOA at real temperature; do not assume energy rating or SOA scales linearly with number of devices. Do not parallel unlike MPNs.

## Decision proposal
Original research case: 5+5. Current preferred comparison candidate per R19 is 6+6 IAUTN15S6N025T for common CHG/DSG only; 5+5 and 8+8 remain alternatives. Additional MOTOR/AUX switches are not included in this count. External gate drive with adequate VGS required unless a different MOSFET with guaranteed low-voltage Rds is selected. Not fixed quantity, no purchase or fabrication authorization. All price/availability and local sourcing deferred to R36.

## Sources
- https://www.infineon.com/assets/row/public/documents/10/49/infineon-iautn15s6n025t-datasheet-en.pdf (table p.3–5; text accessible, PDF screenshot failed)
- https://www.infineon.com/part/IAUTN15S6N025T
- https://www.infineon.com/part/IAUTN15S6N025
- https://www.infineon.com/part/IRF150P221
- https://www.nexperia.com/product/PSMN2R3-100SSE
- https://www.infineon.com/part/BSC088N15LS5
- https://www.infineon.com/part/BSC105N15LS5
