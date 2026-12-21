// The guide's character, made of the Verixa logo itself: the hexagon is the head, the eyes sit inside the check, and
// the check's long arm reaches out like an antenna. The shapes follow verixa-logo.png.
const HEX = 'M93 14L174 61V138L93 186 12 138V61z';
const CHECK = 'M27 78H61L92 121 151 62Q164 49 194 45 182 52 172 65L80 156z';

export default function GuideAvatar({ talking = false }: { talking?: boolean }) {
  return (
    <svg className={'ga' + (talking ? ' talking' : '')} viewBox="0 0 200 232" aria-hidden="true">
      <defs>
        <linearGradient id="ga-shell" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#8D7BFF" /><stop offset="1" stopColor="#4A36D6" /></linearGradient>
        <linearGradient id="ga-check" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stopColor="#5642EC" /><stop offset="1" stopColor="#A594FF" /></linearGradient>
        <linearGradient id="ga-visor" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#1C1938" /><stop offset="1" stopColor="#08070F" /></linearGradient>
        <linearGradient id="ga-body" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#3A3170" /><stop offset="1" stopColor="#15122B" /></linearGradient>
        <clipPath id="ga-clip"><path d="M93 6L182 57V142L93 194 4 142V57z" /></clipPath>
      </defs>
      <path d="M26 232c0-34 26-50 67-50s67 16 67 50z" fill="url(#ga-body)" />
      <path d="M62 190l31 20 31-20" fill="none" stroke="#7B66EA" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
      <path d={HEX} fill="url(#ga-visor)" stroke="url(#ga-shell)" strokeWidth="15" strokeLinejoin="round" />
      <path d={CHECK} fill="none" stroke="#0D0B1C" strokeWidth="13" strokeLinejoin="round" clipPath="url(#ga-clip)" />
      <path d={CHECK} fill="url(#ga-check)" />
      <g className="ga-eyes" fill="#7FF0E2">
        <rect x="76" y="59" width="12" height="25" rx="6" /><rect x="104" y="59" width="12" height="25" rx="6" />
      </g>
    </svg>
  );
}
