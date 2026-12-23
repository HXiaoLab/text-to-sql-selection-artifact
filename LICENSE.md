# Licenses for the text-to-SQL selection artifact

## Research software

The MIT License below covers the author's original software for selecting candidates, replaying experiments, checking results and plotting measurements.

Copyright (c) 2026 He Xiao

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

## Documentation and original research measurements

He Xiao licenses the original prose, figures, and independently measured counts and timings in this artifact under [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/). When reusing these materials, credit He Xiao and this artifact, link to the license, and indicate any changes.

## Upstream material

Third-party datasets, generator outputs, model weights and software retain their own licenses. This package distributes group assignments, recorded judgments, scores, execution labels, timing counters and code. Obtain original benchmark and model inputs from their providers. See the [source guide](data/README.md) for versions and terms.

The numerical records for [Spider](data/README.md) incorporate generator priors from A. Ni et al.'s [LEVER verification archive](https://github.com/niansong1996/lever/tree/8173b747e6e1351176fe8ae6e3885db1bc63ab04#data) under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). The noncommercial terms continue to apply to this material. We replaced the candidate strings and execution output with equality classes and added scores, execution metadata and measurements. The author's license extends only to the author's own rights.

The typography, palette and export baselines in [the figure script](figures/plot.py) are from [Academic Figure Skill](https://github.com/TingxiYu/academic-figure-skill/tree/1df9940dd01ac939f072b12fe28d6353b79b90f9), copyright 2025 Academic Figure Skill Contributors, under [Apache License 2.0](figures/LICENSE-Apache-2.0.txt). This adaptation adds input checks, a worked example, paired charts, direct labels and the PVLDB column layout.


The [BIRD benchmark](https://bird-bench.github.io/) and [Mini-Dev](https://huggingface.co/datasets/birdsql/bird_mini_dev) identify [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The Spider tests use the [published instances](https://github.com/ramild/TestSuite/tree/bbbbfb1beb6a57da199b662b5f82543d01b60321) accompanying [Osokin, Saparina and Yarullin (2023)](https://aclanthology.org/2023.findings-eacl.168/). The original data and model providers' terms govern their files.

## DPC software license


```
MIT License

Copyright (c) 2026 DPC Authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
