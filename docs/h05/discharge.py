"""Future MOTOR discharge interlock. Abstract signals, milliseconds. No commands to hardware."""

from dataclasses import dataclass


@dataclass
class Discharge:
    previous: bool = False
    previous_clear: bool = False
    active: bool = False
    complete: bool = False
    fault: bool = False
    started: int = 0
    below: int | None = None
    last: int = -1

    def tick(
        self,
        now,
        *,
        request=True,
        clear=False,
        m_off=True,
        p_off=True,
        c_off=True,
        drive_request=False,
        volts=73.0,
        sensor=True,
        cool=True,
        physical_off=True,
        reset=False,
    ):
        rise = request and not self.previous
        ack = clear and not self.previous_clear
        self.previous = request
        self.previous_clear = clear
        context = all(
            (
                sensor,
                m_off,
                p_off,
                c_off,
                cool,
                not drive_request,
                0 <= volts <= 80,
                now > self.last,
                not reset,
            )
        )
        self.last = now
        if not context:
            self.fault = True
        elif self.fault and not request and ack and physical_off:
            self.fault = False
        if not request or self.fault:
            self.complete = self.active = False
            self.below = None
            return False, False
        if rise and not physical_off:
            self.fault = True
        if rise and physical_off:
            self.active = True
            self.started = now
        if self.active and now - self.started >= 12000:
            self.fault = True
        if self.active and volts <= 2.5:
            self.active = False
            self.complete = True
        if self.complete and volts > 2.5:
            self.fault = True
        if self.fault:
            self.active = self.complete = False
            return False, False
        if self.complete and physical_off:
            if self.below is None:
                self.below = now
        else:
            self.below = None
        return self.active, self.below is not None and now - self.below >= 100


def tests():
    d = Discharge()
    assert d.tick(0) == (True, False)
    assert d.tick(9804, volts=2.49, physical_off=False) == (False, False)
    assert d.tick(9810, volts=2.48) == (False, False)
    assert d.tick(9909, volts=2.48) == (False, False)
    assert d.tick(9910, volts=2.48) == (False, True)
    assert d.tick(9911, volts=4) == (False, False) and d.fault
    for change in (
        {"m_off": False},
        {"p_off": False},
        {"c_off": False},
        {"drive_request": True},
        {"sensor": False},
        {"volts": float("nan")},
        {"cool": False},
        {"reset": True},
        {"volts": 90},
        {},
    ):
        d = Discharge()
        assert d.tick(1)[0]
        assert (
            d.tick(12001 if not change else 2, **change) == (False, False) and d.fault
        )
        assert d.tick(13000, clear=True) == (False, False)
        d.tick(13001, request=False, clear=True)
        assert d.fault
        d.tick(13002, request=False)
        d.tick(13003, request=False, clear=True)
        assert not d.fault
        assert d.tick(13004)[0]
    print("PASS discharge sequence, rebound and ten blocking scenarios")


if __name__ == "__main__":
    tests()
