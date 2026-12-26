"""Exact tied-event histograms on one allocated NVIDIA device via the CUDA driver."""

import ctypes as ct
import math
import subprocess
from itertools import groupby

import km

# Each observation adds one count to a (group, time, censor/event) bin.
KERNEL = b"""
.version 7.0
.target sm_75
.address_size 64
.visible .entry count_exits(.param .u64 src, .param .u64 dst, .param .u32 n) {
    .reg .pred p;
    .reg .u32 r<8>;
    .reg .u64 a<6>;
    ld.param.u64 a0, [src];
    ld.param.u64 a1, [dst];
    ld.param.u32 r0, [n];
    mov.u32 r1, %ctaid.x;
    mov.u32 r2, %ntid.x;
    mov.u32 r3, %tid.x;
    mad.lo.u32 r4, r1, r2, r3;
    setp.ge.u32 p, r4, r0;
    @p bra done;
    mul.wide.u32 a2, r4, 4;
    add.u64 a3, a0, a2;
    ld.global.u32 r5, [a3];
    mul.wide.u32 a4, r5, 4;
    add.u64 a5, a1, a4;
    atom.global.add.u32 r6, [a5], 1;
done:
    ret;
}
"""


def histogram(indices, bins):
    driver = ct.CDLL("libcuda.so.1")
    pointer, ref = ct.c_void_p, ct.byref

    def call(fn, *args):
        status = getattr(driver, fn)(*args)
        if status:
            raise RuntimeError(f"CUDA {fn} failed ({status})")

    call("cuInit", 0)
    count = ct.c_int()
    call("cuDeviceGetCount", ref(count))
    if count.value != 1:
        raise RuntimeError("Expected exactly one allocated GPU")
    context, module, kernel, src, dst = (pointer() for _ in range(5))
    call("cuCtxCreate_v2", ref(context), 0, 0)
    try:
        call("cuModuleLoadData", ref(module), ct.c_char_p(KERNEL))
        call("cuModuleGetFunction", ref(kernel), module, b"count_exits")
        inputs = (ct.c_uint32 * len(indices))(*indices)
        output = (ct.c_uint32 * bins)()
        call("cuMemAlloc_v2", ref(src), ct.c_size_t(ct.sizeof(inputs)))
        call("cuMemAlloc_v2", ref(dst), ct.c_size_t(ct.sizeof(output)))
        call("cuMemcpyHtoD_v2", src, inputs, ct.c_size_t(ct.sizeof(inputs)))
        call("cuMemsetD32_v2", dst, 0, ct.c_size_t(bins))
        n = ct.c_uint32(len(inputs))
        args = (pointer * 3)(ct.addressof(src), ct.addressof(dst), ct.addressof(n))
        call(
            "cuLaunchKernel",
            kernel,
            (len(indices) + 255) // 256,
            1,
            1,
            256,
            1,
            1,
            0,
            None,
            args,
            None,
        )
        call("cuMemcpyDtoH_v2", output, dst, ct.c_size_t(ct.sizeof(output)))
        return list(output)
    finally:
        call("cuCtxDestroy_v2", context)


def analyze(rows):
    keys = sorted({(g, t) for t, _, g in rows})
    index = {key: i for i, key in enumerate(keys)}
    counts = histogram([2 * index[g, t] + int(event) for t, event, g in rows], 2 * len(keys))
    series, metrics = [], []
    for g, entries in groupby(keys, key=lambda key: key[0]):
        times = list(entries)
        n = sum(counts[2 * index[key]] + counts[2 * index[key] + 1] for key in times)
        s, risk, events, median = 1.0, n, 0, -1
        for key in times:
            i = 2 * index[key]
            c, d = counts[i : i + 2]
            s *= (risk - d) / risk
            if median < 0 and s <= 0.5 + 1e-14:
                median = key[1]
            series.append([g, key[1], risk, d, c, s])
            events += d
            risk -= c + d
        metrics.append([g, n, events, median])
    data = "".join(" ".join(map(str, r)) + "\n" for r in rows)
    ref = subprocess.check_output(
        ["Rscript", "--vanilla", "-e", km.R], input=data, text=True, timeout=30
    )
    values = []
    for row, line in zip(series, ref.splitlines(), strict=True):
        check = list(map(float, line.split()))
        if row[:5] != check[:5] or not math.isclose(row[5], check[5], abs_tol=1e-12, rel_tol=1e-10):
            raise ValueError("GPU and R disagree")
        values.append(check[5])
    return dict(n=len(rows), series=series, metrics=metrics, r_values=values)
