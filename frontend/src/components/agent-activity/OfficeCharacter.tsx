import { useId, type CSSProperties } from "react";
import type { SceneNode } from "./OperationsScene3D";
import "./OfficeCharacter.css";

// Positions in the 1536 × 1024 office. The wrist lands on the keyboard at (140, 102).
const seats = [
  { x: 242, y: 170, scale: 1, mirror: false },
  { x: 650, y: 147, scale: .96, mirror: true },
  { x: 216, y: 640, scale: 1.27, mirror: false },
  { x: 722, y: 610, scale: 1.13, mirror: true },
];
const jackets = [
  ["#8a99bf", "#344063", "#141a31"],
  ["#80b7bd", "#285966", "#142237"],
  ["#e6b287", "#924733", "#3a2328"],
  ["#c2afdc", "#6f568e", "#29223b"],
];

export function OfficeCharacter({ node, seat, receiving }: {
  node: SceneNode;
  seat: number;
  receiving: boolean;
}) {
  const prefix = useId().replace(/:/g, "");
  const paint = (name: string) => "url(#" + prefix + name + ")";
  const { x, y, scale, mirror } = seats[seat];
  const variant = node.sex ?? "neutral";
  const seed = Array.from(node.id).reduce((n, c) => (n * 31 + c.charCodeAt(0)) >>> 0, 0);
  const state = node.running ? "executing" : node.liveState ?? "idle";
  const typing = state === "executing" || state === "conversing";
  const shades = {
    skin: ["#ffe0b7", "#ce895f", "#79402f"],
    hair: ["#946852", "#49302b", "#1a1420"],
    coat: jackets[seed % jackets.length],
    chair: ["#545668", "#262837", "#131526"],
    metal: ["#f3d9ba", "#968584", "#433a46"],
  };
  const style = {
    left: x / 1536 * 100 + "%", top: y / 1024 * 100 + "%",
    width: 180 * scale / 1536 * 100 + "%",
    transform: mirror ? "scaleX(-1)" : undefined,
    "--phase": -(seed % 47) / 10 + "s",
  } as CSSProperties;
  return <svg className="office-person" viewBox="0 0 180 240" aria-hidden="true"
    style={style} data-variant={variant} data-state={state} data-typing={typing}
    data-receiving={receiving}>
    <defs>
      {Object.entries(shades).map(([name, colors]) =>
        <linearGradient key={name} id={prefix + name} x1="75%" y1="0%" x2="30%" y2="100%">
          <stop stopColor={colors[0]} />
          <stop offset=".35" stopColor={colors[1]} />
          <stop offset="1" stopColor={colors[2]} />
        </linearGradient>)}
      <radialGradient id={prefix + "shadow"}>
        <stop stopColor="#0d0811" stopOpacity=".9" />
        <stop offset="1" stopColor="#0d0811" stopOpacity="0" />
      </radialGradient>
    </defs>
    <ellipse cx="92" cy="219" rx="88" ry="21" fill={paint("shadow")} />
    {/* Legs, shoes and chair base remain planted while the upper body moves. */}
    <path d="M66 138Q111 133 151 139Q161 146 154 170L145 199H125L130 164L75 170Z" fill="#171622" />
    <path d="M125 196L145 193Q148 201 163 203Q171 211 151 212L124 208Z" fill="#10101b" />
    <path d="M64 147Q105 141 134 151Q146 156 138 178L126 211L104 207L112 176L68 177Z" fill={paint("chair")} />
    <path d="M105 203Q118 211 126 206Q131 214 149 214Q156 224 134 224L102 217Z" fill="#151421" stroke="#674b42" />
    <path d="M29 162L86 153L125 164Q128 179 78 185L31 176Z" fill={paint("chair")} />
    <path d="M73 174V211M72 208L28 221M72 208L123 219M72 208L72 230M72 208L42 204" fill="none" stroke="#191926" strokeWidth="7" strokeLinecap="round" />
    {[ [28,223],[123,221],[72,232],[42,206] ].map(([cx,cy]) => <circle key={cx} cx={cx} cy={cy} r="5" fill="#14131f" />)}
    <g className="person-torso">
      <path d="M63 75L79 112L116 99" stroke={paint("coat")} strokeWidth="15" fill="none" strokeLinecap="round"/>
      <path className="person-fingers" d="M110 101q7-11 17-5l6 4-20 6Z" fill={paint("skin")}/>
      <path d="M76 45L95 45L98 70L72 69Z" fill={paint("skin")} />
      <path d="M72 60L98 65Q117 66 118 91L106 134L112 153Q73 167 49 151L40 98Q38 70 72 60Z" fill={paint("coat")}/>
      <path d="M67 64L69 56Q85 56 99 62L102 70Z" fill={paint("coat")} stroke="#ffffff36" />
      <path d="M48 90Q78 99 106 88M90 146L106 136M78 144L102 141" fill="none" stroke="#09091d" strokeOpacity=".32" strokeWidth="2"/>
      <g className="person-head">
        <path d="M70 31Q68 11 92 14Q107 16 107 33L111 39L108 41Q107 56 99 56L79 50Z" fill={paint("skin")} />
        <path d="M97 46Q94 34 88 39Q84 47 93 47L91 53Q67 54 64 34Q57 15 79 9Q106 4 109 25L101 28Z" fill={paint("hair")} />
        {variant === "female" && <>
          <path d="M106 27Q94 38 93 49Q86 62 70 54Q46 35 65 15Q91-6 106 17Z" fill={paint("hair")}/>
          <path className="person-ponytail" d="M68 33Q42 22 47 52Q52 72 39 88Q68 84 65 56L63 41Z" fill={paint("hair")}/>
          <path d="M54 33L64 41" stroke="#dea96a" strokeWidth="4" />
        </>}
        {variant === "male" && <path d="M64 35Q53 18 67 11L66 8L74 10Q83 2 105 13L110 22Q99 18 91 23L80 27Z" fill={paint("hair")} />}
        {variant === "neutral" && <path d="M61 35Q53 5 84 5Q111 6 108 30L101 44L92 53Q68 53 61 35Z" fill={paint("hair")} />}
        <path d="M67 31Q64 6 85 8Q104 8 98 37" stroke="#212130" strokeWidth="5" fill="none" />
        <path d="M66 24Q69 6 85 8Q99 8 99 27" stroke="#cca793" strokeWidth="1.5" fill="none"/>
        <ellipse cx="96" cy="39" rx="8" ry="11" fill={paint("chair")} stroke="#161423" strokeWidth="2" />
        <ellipse cx="98" cy="39" rx="4" ry="7" fill="#171929" stroke={typing ? "#69ffdb" : "#b3a5db"} strokeWidth="1.5" />
      </g>
      <g className="person-arm">
        <path d="M109 81Q116 76 121 88L132 112L114 124L99 97Q97 86 109 81Z" fill={paint("coat")} />
        <path d="M112 117L130 106L134 114L115 125Z" fill={paint("coat")} />
        <path d="M117 124L131 112L144 101Q152 94 160 102L166 107L151 108L135 126Q124 134 117 124Z" fill={paint("skin")} />
        <path d="M151 100L160 105M148 102L156 107" stroke="#9e553d" fill="none" />
      </g>
    </g>
    <path d="M26 97L93 109Q101 110 98 125L90 169Q87 182 74 180L32 173Q23 169 26 156L30 139L20 106Q18 98 26 97Z" fill={paint("chair")} stroke={paint("metal")} strokeWidth="5" />
    <path d="M30 106L89 116L82 155L40 147Z" fill="#161827" opacity=".6" />
    <path d="M34 157L82 166M37 150L76 157" stroke="#80809a" opacity=".32"/>
    <path d="M85 176Q107 176 106 144L125 138" stroke={paint("metal")} fill="none" strokeWidth="5"/>
    <path d="M94 145L124 136" stroke="#2b2830" strokeLinecap="round" strokeWidth="8" />
  </svg>;
}
