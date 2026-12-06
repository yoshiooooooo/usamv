"""Minimal ISO-BMFF helpers for fragmented MP4 HLS segments.

At render time:   strip_sidx()   removes 32-bit sidx boxes (they would overflow).
At serve time:    retime()       shifts every track's tfdt by a per-track delta,
                                 turning a pre-rendered segment into segment n of
                                 a never-ending live timeline. Nothing is re-encoded.
"""
import struct

CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl", b"mvex", b"moof", b"traf", b"edts", b"dinf"}


def iter_boxes(b, start=0, end=None):
    end = len(b) if end is None else end
    off = start
    while off + 8 <= end:
        size, typ = struct.unpack_from(">I4s", b, off)
        hdr = 8
        if size == 1:
            size = struct.unpack_from(">Q", b, off + 8)[0]
            hdr = 16
        elif size == 0:
            size = end - off
        if size < hdr or off + size > end:
            raise ValueError("corrupt box")
        yield typ, off, size, hdr
        off += size


def strip_sidx(b):
    out = bytearray()
    for typ, off, size, _ in iter_boxes(b):
        if typ != b"sidx":
            out += b[off:off + size]
    return bytes(out)


def init_timescales(init):
    """{track_id: timescale} from an init segment (moov/trak/tkhd + mdia/mdhd)."""
    res = {}
    for typ, off, size, hdr in iter_boxes(init):
        if typ != b"moov":
            continue
        for t2, o2, s2, h2 in iter_boxes(init, off + hdr, off + size):
            if t2 != b"trak":
                continue
            tid = ts = None
            for t3, o3, s3, h3 in iter_boxes(init, o2 + h2, o2 + s2):
                if t3 == b"tkhd":
                    v = init[o3 + h3]
                    tid = struct.unpack_from(">I", init, o3 + h3 + (20 if v == 1 else 12))[0]
                elif t3 == b"mdia":
                    for t4, o4, s4, h4 in iter_boxes(init, o3 + h3, o3 + s3):
                        if t4 == b"mdhd":
                            v = init[o4 + h4]
                            ts = struct.unpack_from(">I", init, o4 + h4 + (20 if v == 1 else 12))[0]
            if tid is not None and ts:
                res[tid] = ts
    return res


def tfdt_positions(b):
    """[(track_id, absolute offset of the tfdt value, version)] for every traf."""
    pos = []
    for typ, off, size, hdr in iter_boxes(b):
        if typ != b"moof":
            continue
        for t2, o2, s2, h2 in iter_boxes(b, off + hdr, off + size):
            if t2 != b"traf":
                continue
            tid = None
            tf = None
            for t3, o3, s3, h3 in iter_boxes(b, o2 + h2, o2 + s2):
                if t3 == b"tfhd":
                    tid = struct.unpack_from(">I", b, o3 + h3 + 4)[0]
                elif t3 == b"tfdt":
                    tf = (o3 + h3 + 4, b[o3 + h3])
            if tid is not None and tf:
                pos.append((tid, tf[0], tf[1]))
    return pos


def read_tfdts(b):
    out = {}
    for tid, p, v in tfdt_positions(b):
        out[tid] = struct.unpack_from(">Q", b, p)[0] if v == 1 else struct.unpack_from(">I", b, p)[0]
    return out


def retime(b, shift):
    """shift: {track_id: ticks to add}. Requires 64-bit tfdt (ffmpeg writes v1)."""
    out = bytearray(b)
    for tid, p, v in tfdt_positions(out):
        if v != 1:
            raise ValueError("tfdt v0 not supported")
        val = struct.unpack_from(">Q", out, p)[0] + shift.get(tid, 0)
        if val < 0:
            raise ValueError("negative tfdt")
        struct.pack_into(">Q", out, p, val)
    return bytes(out)


def _trex_defaults(init):
    """{track_id: default_sample_duration} from moov/mvex/trex."""
    out = {}
    for typ, off, size, hdr in iter_boxes(init):
        if typ != b"moov":
            continue
        for t2, o2, s2, h2 in iter_boxes(init, off + hdr, off + size):
            if t2 == b"mvex":
                for t3, o3, s3, h3 in iter_boxes(init, o2 + h2, o2 + s2):
                    if t3 == b"trex":
                        tid, _sdi, dur = struct.unpack_from(">III", init, o3 + h3 + 4)
                        out[tid] = dur
    return out


def _parse_traf(b, o2, h2, s2):
    info = {"tid": None, "def_dur": None, "tfdt": None, "trun": None}
    for t3, o3, s3, h3 in iter_boxes(b, o2 + h2, o2 + s2):
        if t3 == b"tfhd":
            flags = int.from_bytes(b[o3 + h3 + 1:o3 + h3 + 4], "big")
            info["tid"] = struct.unpack_from(">I", b, o3 + h3 + 4)[0]
            p = o3 + h3 + 8
            if flags & 0x1: p += 8
            if flags & 0x2: p += 4
            if flags & 0x8:
                info["def_dur"] = struct.unpack_from(">I", b, p)[0]
        elif t3 == b"tfdt":
            v = b[o3 + h3]
            info["tfdt"] = struct.unpack_from(">Q" if v == 1 else ">I", b, o3 + h3 + 4)[0]
        elif t3 == b"trun":
            info["trun"] = (o3, s3, h3)
    return info


def track_end(b, track_id, init_defaults):
    """(tfdt, end) of a track in a single-moof segment."""
    for typ, off, size, hdr in iter_boxes(b):
        if typ != b"moof":
            continue
        for t2, o2, s2, h2 in iter_boxes(b, off + hdr, off + size):
            if t2 != b"traf":
                continue
            i = _parse_traf(b, o2, h2, s2)
            if i["tid"] != track_id:
                continue
            o3, s3, h3 = i["trun"]
            flags = int.from_bytes(b[o3 + h3 + 1:o3 + h3 + 4], "big")
            count = struct.unpack_from(">I", b, o3 + h3 + 4)[0]
            p = o3 + h3 + 8 + (4 if flags & 0x1 else 0) + (4 if flags & 0x4 else 0)
            esz = 4 * sum(1 for f in (0x100, 0x200, 0x400, 0x800) if flags & f)
            dflt = i["def_dur"] or init_defaults.get(track_id, 0)
            total = 0
            for k in range(count):
                total += struct.unpack_from(">I", b, p + k * esz)[0] if flags & 0x100 else dflt
            return i["tfdt"], i["tfdt"] + total
    return None


def drop_last_samples(b, track_id, n_drop):
    """Remove the last n_drop sample entries of a track (bytes stay in mdat,
    unreferenced). Rewrites trun/traf/moof sizes and every trun data_offset."""
    out = bytearray(b)
    moofs = [(off, size, hdr) for typ, off, size, hdr in iter_boxes(out) if typ == b"moof"]
    if len(moofs) != 1:
        raise ValueError("expected one moof")
    m_off, m_size, m_hdr = moofs[0]
    target = None
    for t2, o2, s2, h2 in iter_boxes(out, m_off + m_hdr, m_off + m_size):
        if t2 == b"traf" and _parse_traf(out, o2, h2, s2)["tid"] == track_id:
            target = (o2, s2, h2)
    if target is None:
        raise ValueError("track not found")
    o2, s2, h2 = target
    o3, s3, h3 = _parse_traf(out, o2, h2, s2)["trun"]
    flags = int.from_bytes(out[o3 + h3 + 1:o3 + h3 + 4], "big")
    count = struct.unpack_from(">I", out, o3 + h3 + 4)[0]
    if n_drop <= 0 or n_drop >= count:
        raise ValueError("bad drop count")
    esz = 4 * sum(1 for f in (0x100, 0x200, 0x400, 0x800) if flags & f)
    first = o3 + h3 + 8 + (4 if flags & 0x1 else 0) + (4 if flags & 0x4 else 0)
    cut_from = first + (count - n_drop) * esz
    shrink = n_drop * esz
    struct.pack_into(">I", out, o3 + h3 + 4, count - n_drop)
    del out[cut_from:cut_from + shrink]
    struct.pack_into(">I", out, o3, s3 - shrink)
    struct.pack_into(">I", out, o2, s2 - shrink)
    struct.pack_into(">I", out, m_off, m_size - shrink)
    # mdat moved `shrink` bytes closer to the moof start: fix every data_offset
    for t2, q2, z2, k2 in iter_boxes(out, m_off + m_hdr, m_off + m_size - shrink):
        if t2 != b"traf":
            continue
        for t3, q3, z3, k3 in iter_boxes(out, q2 + k2, q2 + z2):
            if t3 == b"trun":
                f = int.from_bytes(out[q3 + k3 + 1:q3 + k3 + 4], "big")
                if f & 0x1:
                    do = struct.unpack_from(">i", out, q3 + k3 + 8)[0]
                    struct.pack_into(">i", out, q3 + k3 + 8, do - shrink)
    return bytes(out)
