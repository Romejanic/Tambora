#version 460
// phase 1 gate triangle (after Slipstream vktest)
layout(location = 0) out vec3 vColor;
void main() {
    const vec2 p[3] = vec2[](vec2(0, -0.7), vec2(-0.7, 0.7), vec2(0.7, 0.7));
    vColor = vec3(gl_VertexIndex == 0, gl_VertexIndex == 1, gl_VertexIndex == 2);
    gl_Position = vec4(p[gl_VertexIndex], 0.5, 1);
}
