"""Experiments (V0-029): did a change to some pages make AI answers cite them more?

An experiment names treatment pages (the ones that will change) and control
pages (similar ones that won't), records when and what was changed, and keeps
dated observations of each page: "cited in k of n answers". Observations
before the first change are the baseline. The analysis compares each group's
baseline with what came after, with 95% intervals, and the treatment's change
with the control's.

* :mod:`indexa.experiments.model`: the data format, checks and storage.
* :mod:`indexa.experiments.analysis`: baseline against after, treatment against control.
* :mod:`indexa.experiments.commands`: ``indexa experiment``.

The format is ``schemas/experiment.v1.json``. Indexa never changes a site
itself: changes are made by the person and recorded here.
"""
