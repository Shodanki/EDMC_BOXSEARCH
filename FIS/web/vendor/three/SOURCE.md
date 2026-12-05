<!--
This Source Code Form is subject to the terms of the Mozilla Public
License, v. 2.0. If a copy of the MPL was not distributed with this
file, You can obtain one at https://mozilla.org/MPL/2.0/.
SPDX-License-Identifier: MPL-2.0
Copyright (c) 2025-2026 Shodanki
-->
# Three.js - third-party code, shipped unchanged

* Project: three.js - https://threejs.org - https://github.com/mrdoob/three.js
* Licence: MIT, see `LICENSE` in this folder ("Copyright © 2010-2024 three.js authors")
* Version: 0.170.0 (r170), taken from the npm package
  https://registry.npmjs.org/three/-/three-0.170.0.tgz
  integrity sha512-FQK+LEpYc0fBD+J8g6oSEyyNzjp+Q7Ks1C568WWaoMRLW+TkNNWmenWeGgJjV105Gd+p/2ql1ZcjYvNiPZBhuQ==
  (checked against the npm registry when copied, 10.11.2026)
* Files: `build/three.module.js` -> `three.module.js`,
  `examples/jsm/controls/OrbitControls.js` -> `addons/controls/OrbitControls.js`
* SHA-256 of the shipped files (as committed, recorded 05.12.2026):
  * `three.module.js` `ce1fa418de16a19495a9f72495580e3015d7745c296d3ce0485897f902ddedfb`
  * `addons/controls/OrbitControls.js` `80efaadea4f8a636a65fb0bd08bfef62f3d93a0bb94e2e7500f23176c5c07f4e`
  * `LICENSE` `4c40a1ef62450b857c3b2aaf294936304cd552d965fbcd9d32d4c5bcf4ba4454`

Shipped with SHBOX FIS so the 3D views work without internet and the browser
does not ask a CDN on every page load. To update: replace both files with the
same version of one npm package and change the version here.
