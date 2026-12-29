#version 450
layout(location = 0) out vec4 color;
void main() {
    // Asymmetric pattern exposes stale rows, upside-down output and swapped channels.
    color = vec4(float(gl_FragCoord.x < 43.0), float(gl_FragCoord.y < 79.0),
                 float(gl_FragCoord.x > gl_FragCoord.y), 1.0);
}
