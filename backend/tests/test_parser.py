from app.serial_io.parser import LineFramer, SimulationParser


def test_split_and_merged_frames():
    f = LineFramer()
    data = b"SIM,M01,1.5,N.m\r\nSIM,M01,2.5,N.m\r\nSIM,M01,3"
    out = f.feed(data[:7]) + f.feed(data[7:25]) + f.feed(data[25:]) + f.feed(b".5,N.m\r\n")
    assert out == [b"SIM,M01,1.5,N.m", b"SIM,M01,2.5,N.m", b"SIM,M01,3.5,N.m"]


def test_sim_parser():
    p = SimulationParser()
    r = p.parse(b"SIM,M03,19.82,N.m")
    assert r.status == "ok" and str(r.value) == "19.82" and r.unit == "N·m"
    assert p.parse(b"garbage").status == "error"


def test_tonichi_parser():
    from app.serial_io.parser import get_parser
    p = get_parser("tonichi")
    r = p.parse(b"RE,0446, 014.00,-,--")
    assert r.status == "ok" and str(r.value) == "14.00" and r.unit is None
    assert p.parse(b"garbage").status == "error"


def test_tonichi_negative_ccw():
    from app.serial_io.parser import get_parser
    p = get_parser("tonichi")
    assert str(p.parse(b"RE,0447,-014.00,-,--").value) == "-14.00"
    assert str(p.parse(b"RE,0447, -014.00,-,--").value) == "-14.00"
    assert str(p.parse(b"RE,0447,- 14.00,-,--").value) == "-14.00"
