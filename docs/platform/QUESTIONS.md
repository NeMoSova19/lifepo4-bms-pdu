# H03 · вопросы на согласование

Черновики, отправки не было. Перед обращением подтвердить адресата, доступный номер ревизии кристалла и конкретной EVK. Для переписки достаточно номеров открытых документов. Архивы, исходники и внутренние материалы не прикладывать.

## Qorvo · PAC25140-T, EVK1 Rev B, PAC2514x User Guide 1.5, data sheet D.2

1. Which analog register map applies to PAC25140-T without suffix N? Sections 6 and 8 assign different functions to 00h–05h and 2Bh. Does CPM have a separate selector, or is one section inapplicable? Please provide the correct mapping, silicon revision identification method, POR values and current errata.
2. Which VP set point, initial HV-BUCK frequency, frequency-change sequence, sense limit and minimum load apply before firmware runs? How should the 15 V entry and conflicting reset fields in section 6 be reconciled with D.2? Please confirm start-up restrictions on capacitance, power-good timing and restart after UVLO.
3. Is a single 16-bit SSP transfer with continuous chip select equivalent to the two 8-bit transfers of section 4? What restrictions apply to readback, protected writes, unlock lifetime and access following a system or AFE reset?
4. Which output does OCD disable? Please confirm the complete routing truth table for SCP, OCC and OCD, including CHG/DSG held asserted by the MCU, reverse current, MCU halt, and re-enable on clearing the fault. Which documented outputs provide a hardware veto to an external gate driver during brownout?
5. Please confirm the SCP, OCC and OCD reference nodes, polarity, DAC endpoints, gain dependency, guaranteed offset, hysteresis, deglitch code 3 and worst-case delay over supply and temperature. Which calibration values apply to protection independently of IADC? How does IMUX selection affect protection?
6. For the AFE WWDT, please specify oscillator tolerance over temperature, the first counter load, the exact edge cases at WINDOW and zero, access latency, and what resets or remains latched in each power state. How can an external circuit reliably observe a watchdog reset? Can the digital WWDT operate independently?
7. Can PD0 and PD5 be paired for CAN TX and RX while PF4 is AD4, with I²C on PE0/PE1? Please confirm the required electrical mode for I²C including open-drain behavior, the availability of PE4/PE5 and actual pin states during POR, SWD and watchdog resets.
8. Which standalone SDK release and errata correspond to the PAC25xxx examples 1.1.0 and embedded SDK 1.0.0? Please confirm the supported toolchain, A2 project file list and redistribution terms for project firmware built with that SDK.

## ETA Solutions · ETA3000D2I, DFN2x2-8L

1. Please provide the latest controlled data sheet and an application diagram for the D2I variant. Which capacitor connections, effective capacitance and inductor ratings apply to this package?
2. What are the absolute and recommended EN voltage limits relative to BATN, EN pull-up source, minimum and maximum current at 0.4 V and 1.2 V, input leakage, and disable delay over temperature? Is an external default-off pull-down supported, including during partial supply?
3. What behavior is guaranteed for EN held low, loss of BATC, missing top or bottom cell, and all cell connections removed while the isolated control side is powered? Please clarify backfeed paths, STAT validity, quiescent current and the required order of connection.
4. Which limits apply to actual cell transfer current, local overcurrent, preconditioning, temperature and restart for adjacent stages? Can the manufacturer recommend a qualified independent off-state circuit for a floating channel?

## Infineon · IAUTN15S6N025T

Please provide guidance for verifying the turn-off trajectory of a parallel bank with an external clamp, including short nonrectangular pulses, hot-case SOA, transient current imbalance, and repetitive events. Which conditions require characterization beyond the single-pulse curves? What measurements are needed to justify sharing assumptions?

Для закрытия вопроса сохранить ответ с датой, применимостью к ревизии и условиями использования. Публикацию самого ответа согласовывать отдельно.
