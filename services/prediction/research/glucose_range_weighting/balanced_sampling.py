"""Deterministic stratified batches for the Phase 2 development windows."""
from __future__ import annotations

import math

import numpy as np
from torch.utils.data import Sampler

from common import HORIZON_INDEX, RANGES, WindowBundle, range_masks


def allocate_batch(batch_size: int, percentages: tuple[int, int, int]) -> tuple[int, ...]:
    """Allocate integer quotas by largest remainder in low/normal/high order."""
    if len(percentages) != len(RANGES) or any(p < 0 for p in percentages) or sum(percentages) != 100:
        raise ValueError("Expected three nonnegative percentages summing to 100")
    quotas = [divmod(batch_size * percent, 100) for percent in percentages]
    counts = [whole for whole, _ in quotas]
    remainder_order = sorted(range(len(quotas)), key=lambda i: -quotas[i][1])
    for index in remainder_order[:batch_size - sum(counts)]:
        counts[index] += 1
    return tuple(counts)


class BalancedBatchSampler(Sampler[list[int]]):
    """Shuffle each stratum and cycle it whenever its current pool is exhausted."""

    def __init__(self, development: WindowBundle, batch_size: int, percentages: tuple[int, int, int], seed: int):
        if set(development.records.split) != {"development"}:
            raise ValueError("Balanced sampling requires development windows")
        targets = development.dataset.tensors[2][:, HORIZON_INDEX[60]].numpy()
        if not len(targets) or len(targets) != len(development.records) or not np.isfinite(targets).all():
            raise ValueError("Invalid development targets")
        self.pools = [np.flatnonzero(mask) for mask in range_masks(targets).values()]
        if any(len(pool) == 0 for pool in self.pools):
            raise ValueError("Every target range must occur in the development set")
        if batch_size < 1:
            raise ValueError("Batch size must be positive")
        class_index = np.empty(len(targets), dtype=np.int64)
        for index, pool in enumerate(self.pools):
            class_index[pool] = index
        self.class_index = class_index
        self.size = len(targets)
        self.batch_size = batch_size
        self.percentages = percentages
        self.seed = seed
        self.epoch = 1
        self.signature = {"version": 1, "size": self.size, "batch_size": batch_size,
                          "percentages": list(percentages), "seed": seed, "target_minutes": 60}
        self.epoch_counts = np.zeros(len(RANGES), dtype=np.int64)

    def set_epoch(self, epoch: int) -> None:
        self.epoch = epoch

    def __len__(self) -> int:
        return math.ceil(self.size / self.batch_size)

    def __iter__(self):
        rng = np.random.default_rng([self.seed, self.epoch])
        shuffled = [rng.permutation(pool) for pool in self.pools]
        positions = [0] * len(RANGES)
        self.epoch_counts = np.zeros(len(RANGES), dtype=np.int64)
        for start in range(0, self.size, self.batch_size):
            quotas = allocate_batch(min(self.batch_size, self.size - start), self.percentages)
            pieces = []
            for index, quota in enumerate(quotas):
                remaining = quota
                while remaining:
                    if positions[index] == len(shuffled[index]):
                        shuffled[index] = rng.permutation(self.pools[index])
                        positions[index] = 0
                    take = min(remaining, len(shuffled[index]) - positions[index])
                    pieces.append(shuffled[index][positions[index]:positions[index] + take])
                    positions[index] += take
                    remaining -= take
            batch = rng.permutation(np.concatenate(pieces))
            observed = np.bincount(self.class_index[batch], minlength=len(RANGES))
            if tuple(observed) != quotas:
                raise AssertionError("Batch range counts differ from the allocated quotas")
            self.epoch_counts += observed
            yield batch.tolist()
