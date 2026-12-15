import awkward as ak
import numpy as np

# functions creating systematic variations

_GOLDEN = np.uint64(0x9E3779B97F4A7C15)


def _splitmix64(x):
    """SplitMix64 mixing of uint64 values: a fast hash with good bit spread."""
    x = x + _GOLDEN
    x = (x ^ (x >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
    x = (x ^ (x >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
    return x ^ (x >> np.uint64(31))


def _bits(values):
    return np.asarray(values, dtype=np.float64).view(np.uint64)


def jet_pt_resolution(pt):
    """Per-jet resolution factors, normal with mean 1 and 5% width; shape matches jets.

    Each jet's factor is a function of the jet alone (its pT, the summed jet pT of its
    event and its index in the event), not of a random-number state. A run therefore
    gives the same factors whatever the Dask workers, chunk size or processing order,
    so the pt_res_up histograms and the fit are reproducible. Keying on pT alone is
    not enough: NanoAOD stores pT with reduced precision, so many jets share a value.
    """
    counts = ak.num(pt)
    event_sum = ak.flatten(ak.broadcast_arrays(ak.sum(pt, axis=1), pt)[0])
    index = np.asarray(ak.flatten(ak.local_index(pt)), dtype=np.uint64)
    key = _splitmix64(_bits(ak.flatten(pt))) ^ _splitmix64(_bits(event_sum) + index)
    a = _splitmix64(key)
    b = _splitmix64(a)
    # Box-Muller: two uniforms from the top 53 bits, u1 in (0, 1] so the log is finite
    u1 = ((a >> np.uint64(11)).astype(np.float64) + 1.0) / 2.0**53
    u2 = (b >> np.uint64(11)).astype(np.float64) / 2.0**53
    z = np.sqrt(-2.0 * np.log(u1)) * np.cos(2.0 * np.pi * u2)
    return ak.unflatten(1.0 + 0.05 * z, counts)
