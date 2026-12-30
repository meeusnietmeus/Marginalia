#version 440
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float grow;        // 0..1: the rings grow and the name is written
    float open;        // 0..1: the rings burst open and the app shows through
    float clock;       // seconds, for what glimmers by itself
    float headerPart;  // how much of the height is the app's header
    vec2 size;         // of the item, in pixels
    vec2 wordSize;     // of the name, in pixels
    vec4 bark;         // the dark it grows in
    vec4 warm;         // embers and gold
    vec4 cool;         // the green of the finished part
    vec4 paper;        // the ink of the name
};
layout(binding = 1) uniform sampler2D word;      // the name
layout(binding = 2) uniform sampler2D page;      // the app as it was when the rings open...
layout(binding = 3) uniform sampler2D header;    // ... and its header

// The startup animation (see Views/GrowthRings.qml). Lengths are in half heights of the window, from
// its centre.
const float TAU = 6.2831853;
const float RINGS = 11.0;        // rings per unit

float hash(float n) { return fract(sin(n * 127.1) * 43758.5453); }
float hash2(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash2(i), hash2(i + vec2(1, 0)), f.x), mix(hash2(i + vec2(0, 1)), hash2(i + vec2(1, 1)), f.x), f.y);
}
float ease(float t) { t = clamp(t, 0.0, 1.0); return t * t * (3.0 - 2.0 * t); }
float line(float distance, float width, float px) { return 1.0 - smoothstep(width - px, width + px, abs(distance)); }

// A tree doesn't grow in perfect circles.
float wobble(vec2 dir, float r) {
    float n = noise(dir * 1.6 + 7.0) + 0.5 * noise(dir * 3.7 + r * 0.8 + 31.0) + 0.07 * noise(dir * 6.0 + r * 1.5);
    return (n - 0.79) * 0.14;
}

vec3 app(vec2 at) {
    vec2 uv = clamp(at / size, 0.0, 1.0);
    vec4 c = uv.y < headerPart ? texture(header, vec2(uv.x, uv.y / headerPart))
                               : texture(page, vec2(uv.x, (uv.y - headerPart) / (1.0 - headerPart)));
    return c.rgb + bark.rgb * (1.0 - c.a);
}

void main() {
    float unit = 0.5 * size.y;
    float px = 1.0 / unit;
    vec2 pixel = qt_TexCoord0 * size;
    vec2 p = (pixel - 0.5 * size) / unit;
    float dist = length(p);
    vec2 dir = p / max(dist, 1e-4);
    float corner = length(size) / size.y;

    // ---- the opening: a hole with the shape of the rings, slow at first and then all at once
    float bend = wobble(dir, 0.0);
    float burst = open * open * (0.35 + 0.65 * open);
    float hole = open <= 0.0 ? -1.0 : burst * (corner + 0.75) * (1.0 + bend) - 0.02;
    float rim = dist - hole;                      // < 0: inside it
    float lens = 0.10 + 0.34 * open;              // how wide the edge bends what is behind it
    if (rim < -lens) { fragColor = vec4(0.0); return; }

    vec3 color;
    if (rim < 0.0) {
        // ---- the app, seen through the edge as through thick glass
        float k = 1.0 + rim / lens;               // 0 .. 1 at the edge
        float push = k * k * k * 0.16 * (1.0 - 0.6 * open);
        vec2 off = dir * push * unit;
        float split = k * k * 0.006 * unit;
        color = vec3(app(pixel - off - dir * split).r, app(pixel - off).g, app(pixel - off + dir * split).b);
        color *= 1.0 - 0.35 * k * k;
        color += warm.rgb * 0.30 * pow(k, 5.0);
    } else {
        // ---- the rings. While it opens they are pushed out of the way.
        float pushed = max(0.0, hole);
        float r = open <= 0.0 ? dist : dist - pushed * 0.72 * exp(-rim * 1.5);
        float grown = r / (1.0 + wobble(dir, r));
        float place = grown * RINGS + 0.55 * (noise(vec2(grown * 5.0, 3.0)) - 0.5);
        float number = floor(place + 0.5);
        float apart = (place - number) / RINGS;   // to the nearest ring
        float at = number / RINGS;

        // how far it has grown: quickly at first, on past the corners at the end
        float front = 0.03 + (corner + 0.55) * pow(ease(grow * 0.62 + 0.03) / ease(0.65), 1.25) + 1.6 * open;
        float light = exp(-2.2 * dist);
        color = bark.rgb * (0.40 + 0.35 * light) + warm.rgb * 0.13 * light * ease(grow * 3.0);

        // every ring is drawn by a point of light that runs round it, each from another side
        float seed = hash(number + 3.0);
        float turn = fract(atan(dir.y, dir.x) / TAU + seed);
        if (seed > 0.5) turn = 1.0 - turn;
        float drawn = clamp((front - at) / 0.62, 0.0, 2.5);
        float behind = drawn - turn;              // > 0: the light has been here
        if (number > 0.5 && drawn > 0.0) {
            float strong = mod(number, 3.0) < 0.5 ? 1.0 : 0.45;
            float there = smoothstep(0.0, 0.012, behind);
            float before = (1.0 - turn) * TAU * at;        // (the glow is round where it starts, too)
            float lit = max(there, exp(-before * 62.0) * exp(-drawn * 5.0));
            float fresh = exp(-max(0.0, behind) * 5.0) * lit;
            float glowing = exp(-max(0.0, front - at - 0.62) * 1.1);
            float thin = line(apart, 0.0011 + 0.0008 * strong, px);
            float halo = exp(-abs(apart) * 62.0);
            vec3 hot = mix(warm.rgb, vec3(1.0, 0.93, 0.80), fresh);
            color += hot * thin * there * (0.17 * strong + 0.62 * fresh + 0.34 * glowing * strong);
            color += warm.rgb * halo * lit * (0.34 * fresh + 0.05 * glowing);
            // the point itself
            float along = behind * TAU * max(at, 0.05);
            float head = exp(-(along * along + apart * apart) * 5200.0) * step(drawn, 1.05);
            color += vec3(1.0, 0.92, 0.75) * head * 1.5;
            // the wood between the rings
            float grain = noise(dir * 40.0 + vec2(grown * 60.0, number * 7.0));
            color += warm.rgb * there * 0.028 * grain * (1.0 - smoothstep(0.0, 0.05, apart));
        }

        // ---- the dial round the name: its scale, and the day that fills up
        float dialAt = 0.64;
        float round_ = fract(atan(p.x, -p.y) / TAU);      // clockwise from the top
        float filled = ease((grow - 0.22) / 0.62) * 1.02;
        float ghost = 1.0 - ease(open * 5.0);
        if (abs(dist - dialAt) < 0.12 && ghost > 0.0) {
            float tick = (fract(round_ * 120.0 + 0.5) - 0.5) / 120.0 * TAU * dist;
            bool isLong = mod(floor(round_ * 120.0 + 0.5), 10.0) < 0.5;
            float shown = smoothstep(0.0, 0.02, filled - round_) * ghost;
            float scale = line(tick, 0.0009, px) * smoothstep(0.0, 0.004, dist - dialAt - 0.018)
                          * (1.0 - smoothstep(0.0, 0.004, dist - dialAt - (isLong ? 0.050 : 0.033)));
            color += paper.rgb * scale * shown * (isLong ? 0.55 : 0.24);
            float arc = line(dist - dialAt, 0.0036, px) * shown;
            color = mix(color, cool.rgb, arc * 0.95);
            float started = ease(filled * 40.0);
            float glow = max(shown, exp(-(1.0 - round_) * TAU * dialAt * 40.0) * started * ghost);
            color += cool.rgb * exp(-abs(dist - dialAt) * 40.0) * glow * 0.20;
            float gap = filled - round_;
            gap = (gap - floor(gap + 0.5)) * TAU * dialAt;
            float tip = exp(-(gap * gap + (dist - dialAt) * (dist - dialAt)) * 2600.0) * (1.0 - ease((filled - 0.97) * 30.0));
            color += mix(cool.rgb, vec3(1.0), 0.65) * tip * 1.6 * started * ghost;
        }

        // ---- sparks thrown out by the growing edge
        for (int layer = 0; layer < 2; layer++) {
            float cell = layer == 0 ? 0.17 : 0.11;
            vec2 q = p * (1.0 - 0.05 * clock * (1.0 + float(layer))) + vec2(0.0, 0.035 * clock) + float(layer) * 19.7;
            vec2 id = floor(q / cell);
            float h = hash2(id + float(layer) * 57.0);
            if (h < 0.55) continue;
            vec2 spot = (id + 0.25 + 0.5 * vec2(hash(h * 91.0), hash(h * 47.0))) * cell;
            float d = length(q - spot);
            float near = exp(-abs(dist - front * 0.92 + 0.16) * 3.2) + (open > 0.0 ? 1.6 * exp(-rim * 4.0) : 0.0);
            float twinkle = 0.55 + 0.45 * sin(clock * (4.0 + 7.0 * h) + h * 60.0);
            float width = (layer == 0 ? 0.0032 : 0.0020) * (0.6 + h);
            color += mix(warm.rgb, vec3(1.0, 0.95, 0.85), h - 0.4) * near * twinkle
                     * (exp(-d * d / (width * width)) + 0.10 * exp(-d / (width * 4.0)));
        }

        // ---- the first spark
        float spark = exp(-grow * 9.0) * ease(grow * 40.0);
        color += vec3(1.0, 0.86, 0.60) * spark * (exp(-dist * dist * 900.0) * 1.6 + 0.35 * exp(-dist * 11.0));

        // ---- the name, written by the same light
        float bigger = 1.0 + 0.06 * (1.0 - ease(grow * 1.6)) + 0.55 * open;
        vec2 on = (pixel - 0.5 * size) / bigger / wordSize + 0.5;
        if (on.x > 0.0 && on.x < 1.0 && on.y > 0.0 && on.y < 1.0) {
            float edge = mix(-0.15, 1.25, ease((grow - 0.16) / 0.60));
            float ragged = edge - on.x + 0.05 * (noise(on * vec2(34.0, 9.0)) - 0.5);
            float written = smoothstep(0.0, 0.10, ragged);
            float wet = exp(-max(0.0, ragged) * 6.0) * written;
            float ink = texture(word, on).a * written * (1.0 - ease(open * 4.5));
            float sheen = exp(-pow((on.x + 0.25 * on.y - mix(-0.6, 1.9, ease((grow - 0.70) / 0.30))) * 7.0, 2.0));
            vec3 tint = mix(paper.rgb, mix(warm.rgb, vec3(1.0, 0.9, 0.7), 0.4) * 1.25, clamp(wet * 1.3 + 0.75 * sheen, 0.0, 1.0));
            color = mix(color, tint + warm.rgb * 1.2 * open, ink);
        }

        // ---- the burning edge of the hole
        if (open > 0.0) {
            color *= 1.0 - 0.45 * exp(-rim * 9.0);
            color += warm.rgb * 0.75 * exp(-rim * 15.0) * (1.0 - 0.5 * open);
        }
    }
    if (open > 0.0) {
        float fade = 1.0 - ease((open - 0.75) * 4.0);
        color += vec3(1.0, 0.90, 0.68) * exp(-rim * rim * 26000.0) * 1.1 * fade;
        color += cool.rgb * exp(-abs(rim + 0.03) * 45.0) * 0.38 * fade;
    }
    color += (hash2(pixel + fract(clock)) - 0.5) / 160.0;      // no bands in the dark
    float alpha = rim < 0.0 ? smoothstep(-lens, -lens * 0.8, rim) : 1.0;
    fragColor = vec4(clamp(color, 0.0, 1.0), 1.0) * alpha * qt_Opacity;
}
