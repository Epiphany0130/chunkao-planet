<template>
<svg viewBox="0 0 430 240" aria-hidden="true" class="orbit">
  <defs>
    <clipPath id="disc"><circle cx="224" cy="115" r="86"/></clipPath>
    <path id="spark" d="M0 -12 Q1 -1 10 0 Q1 1 0 12 Q-1 1 -10 0 Q-1 -1 0 -12Z"/>
  </defs>
  <g fill="none" stroke="#edbe88" stroke-dasharray="5 7">
    <ellipse cx="218" cy="120" rx="213" ry="74" transform="rotate(-18 218 120)"/>
    <path d="M67 39 Q80 143 351 207"/>
  </g>
  <ellipse cx="227" cy="218" rx="90" ry="6" fill="#f9e2c9"/>
  <circle cx="224" cy="115" r="86" fill="#ff9e45"/>
  <g clip-path="url(#disc)">
    <path d="M119 93 Q226 98 303 11 M126 122 Q246 116 314 41" stroke="#ffba67" stroke-width="16" fill="none"/>
    <path d="M118 110 C172 210 304 155 294 48 L347 138 L271 226 L158 208Z" fill="#ff8035"/>
    <ellipse cx="184" cy="61" rx="22" ry="9" fill="#ffdf9b" transform="rotate(-32 184 61)"/>
    <g fill="#ee7024"><circle cx="265" cy="158" r="10"/><circle cx="249" cy="174" r="5"/></g>
  </g>
  <g transform="rotate(-18 224 115)">
    <path d="M138 99 C44 109 69 143 224 143 C379 143 404 109 310 99 C428 108 424 163 224 163 C24 163 20 108 138 99" fill="#ef782e"/>
    <path d="M138 99 C44 109 69 136 224 136 C379 136 404 109 310 99 C435 105 417 157 224 157 C31 157 13 105 138 99" fill="white" stroke="#ffc274" stroke-width="2.5"/>
    <g fill="#583420">
      <ellipse cx="190" cy="98" rx="5" ry="8"/><ellipse cx="246" cy="98" rx="5" ry="8"/>
      <path d="M209 107 q10 14 20 0" fill="none" stroke="#583420" stroke-width="4" stroke-linecap="round"/>
    </g>
    <g fill="#f47738"><ellipse cx="177" cy="110" rx="10" ry="5"/><ellipse cx="259" cy="110" rx="10" ry="5"/></g>
  </g>
  <g fill="#ff9c29"><use href="#spark" x="96" y="85"/><use href="#spark" x="344" y="153"/><circle cx="384" cy="95" r="3"/><circle cx="141" cy="189" r="3"/></g>
  <g fill="#ffbe38"><use href="#spark" transform="translate(128 26) scale(.65)"/><use href="#spark" x="390" y="185"/><use href="#spark" x="61" y="137"/></g>
  <g transform="translate(322 50) rotate(-16)" stroke="#bf7737" stroke-width="1.6" stroke-linejoin="round">
    <path d="M0 0 L68 -18 L38 24 L23 12 L13 18 L14 7Z" fill="white"/>
    <path d="M14 7 L68 -18 L23 12 L13 18Z" fill="#ffce85"/>
  </g>
  <g transform="translate(37 54) rotate(-22)"><circle r="14" fill="#facc7b"/><path d="M-13 4 H13" stroke="#fff4cb" stroke-width="4"/></g>
</svg>
</template>
