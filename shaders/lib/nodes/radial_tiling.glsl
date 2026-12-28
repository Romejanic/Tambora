// Radial Tiling node. Ported from Blender 5.3.1 Cycles kernel/svm/radial_tiling_shared.h, Copyright 2024-2025 Blender Authors, Apache-2.0
// (docs/THIRD_PARTY.md). Changed: preprocessed to GLSL names; comments and the OSL / geometry-nodes variants dropped. Naming: x_A_y = angle from x to y.
#ifndef TB_NODES_RADIAL
#define TB_NODES_RADIAL
float rtan(float x) { return abs(x) >= 1.5707963 && abs(x) < 1.5708 ? -22877332.0 * sign(x) : tan(x); } // 2-gons: C math gives tan(float(pi / 2)) = -22877332 and the result depends on it
vec4 calculate_out_variables_irregular_circular(bool calculate_r_gon_parameter_field, bool calculate_max_unit_parameter, bool normalize_r_gon_parameter, float r_gon_sides, float r_gon_roundness, vec2 coord, float l_coord) {
  float x_axis_A_coord = atan(coord.y, coord.x) + float(coord.y < 0.0) * TWO_PI;
  float segment_divider_A_angle_bisector = PI / r_gon_sides;
  float segment_divider_A_next_segment_divider = 2.0 * segment_divider_A_angle_bisector;
  float segment_id = floor(x_axis_A_coord / segment_divider_A_next_segment_divider);
  float segment_divider_A_coord = x_axis_A_coord - segment_id * segment_divider_A_next_segment_divider;
  float segment_divider_A_bevel_start = segment_divider_A_angle_bisector - atan((1.0 - r_gon_roundness) * rtan(segment_divider_A_angle_bisector));
  float last_angle_bisector_A_x_axis = PI - floor(r_gon_sides) * segment_divider_A_angle_bisector;
  float last_segment_divider_A_x_axis = 2.0 * last_angle_bisector_A_x_axis;
  float inner_last_bevel_start_A_x_axis = last_angle_bisector_A_x_axis - atan((1.0 - r_gon_roundness) * rtan(last_angle_bisector_A_x_axis));
  float l_last_circle_radius = r_gon_roundness * rtan(last_angle_bisector_A_x_axis) / rtan(0.5 * (segment_divider_A_angle_bisector + last_angle_bisector_A_x_axis));
  vec2 last_circle_center = vec2( (cos(inner_last_bevel_start_A_x_axis) / cos(last_angle_bisector_A_x_axis - inner_last_bevel_start_A_x_axis)) - l_last_circle_radius * cos(last_angle_bisector_A_x_axis), l_last_circle_radius * sin(last_angle_bisector_A_x_axis) - (sin(inner_last_bevel_start_A_x_axis) / cos(last_angle_bisector_A_x_axis - inner_last_bevel_start_A_x_axis)));
  vec2 outer_last_bevel_start = last_circle_center + l_last_circle_radius * vec2(cos(segment_divider_A_angle_bisector), sin(segment_divider_A_angle_bisector));
  float x_axis_A_outer_last_bevel_start = atan(outer_last_bevel_start.y / outer_last_bevel_start.x);
  float outer_last_bevel_start_A_angle_bisector = segment_divider_A_angle_bisector - x_axis_A_outer_last_bevel_start;
  if ((x_axis_A_coord >= x_axis_A_outer_last_bevel_start) && (x_axis_A_coord < TWO_PI - last_segment_divider_A_x_axis - x_axis_A_outer_last_bevel_start)) {
    float bevel_start_A_angle_bisector = segment_divider_A_angle_bisector - segment_divider_A_bevel_start;
    if (((segment_divider_A_coord >= segment_divider_A_bevel_start) && (segment_divider_A_coord < segment_divider_A_next_segment_divider - segment_divider_A_bevel_start)) || (x_axis_A_coord >= TWO_PI - last_segment_divider_A_x_axis - segment_divider_A_bevel_start) || (x_axis_A_coord < segment_divider_A_bevel_start)) {
      float l_angle_bisector = 0.0;
      float r_gon_parameter = 0.0;
      float max_unit_parameter = 0.0;
      l_angle_bisector = l_coord * cos(segment_divider_A_angle_bisector - segment_divider_A_coord);
      float spline_start_A_bevel_start = (1.0 - r_gon_roundness) * segment_divider_A_bevel_start;
      if ((x_axis_A_coord >= TWO_PI - last_segment_divider_A_x_axis - segment_divider_A_angle_bisector) || (x_axis_A_coord < segment_divider_A_angle_bisector)) {
        float effective_roundness = 1.0 - rtan(segment_divider_A_angle_bisector - x_axis_A_outer_last_bevel_start) / rtan(segment_divider_A_angle_bisector);
        float spline_start_outer_last_bevel_start = (1.0 - effective_roundness) * x_axis_A_outer_last_bevel_start;
        if (true) {
          r_gon_parameter = l_angle_bisector * rtan(abs(segment_divider_A_angle_bisector - segment_divider_A_coord));
          if (segment_divider_A_coord < segment_divider_A_angle_bisector) {
            r_gon_parameter *= -1.0;
          }
          if (normalize_r_gon_parameter) {
            float normalize_based_on_l_angle_bisector = l_angle_bisector * rtan(outer_last_bevel_start_A_angle_bisector) + spline_start_outer_last_bevel_start * (0.5 * l_angle_bisector + 0.5) + effective_roundness * x_axis_A_outer_last_bevel_start;
            r_gon_parameter /= normalize_based_on_l_angle_bisector;
          }
        }
      }
      else {
        float spline_start_A_bevel_start = (1.0 - r_gon_roundness) * segment_divider_A_bevel_start;
        if (true) {
          r_gon_parameter = l_angle_bisector * rtan(abs(segment_divider_A_angle_bisector - segment_divider_A_coord));
          if (segment_divider_A_coord < segment_divider_A_angle_bisector) {
            r_gon_parameter *= -1.0;
          }
          if (normalize_r_gon_parameter) {
            float normalize_based_on_l_angle_bisector = l_angle_bisector * rtan(bevel_start_A_angle_bisector) + spline_start_A_bevel_start * (0.5 * l_angle_bisector + 0.5) + r_gon_roundness * segment_divider_A_bevel_start;
            r_gon_parameter /= normalize_based_on_l_angle_bisector;
          }
        }
      }
      if (true) {
        r_gon_parameter = l_angle_bisector * rtan(abs(segment_divider_A_angle_bisector - segment_divider_A_coord));
        if (segment_divider_A_coord < segment_divider_A_angle_bisector) {
          r_gon_parameter *= -1.0;
        }
        if (normalize_r_gon_parameter) {
          if ((x_axis_A_coord >= TWO_PI - last_segment_divider_A_x_axis - segment_divider_A_angle_bisector) || (x_axis_A_coord < segment_divider_A_angle_bisector)) {
            float effective_roundness = 1.0 - rtan(segment_divider_A_angle_bisector - x_axis_A_outer_last_bevel_start) / rtan(segment_divider_A_angle_bisector);
            float spline_start_outer_last_bevel_start = (1.0 - effective_roundness) * x_axis_A_outer_last_bevel_start;
            float normalize_based_on_l_angle_bisector = l_angle_bisector * rtan(outer_last_bevel_start_A_angle_bisector) + spline_start_outer_last_bevel_start * (0.5 * l_angle_bisector + 0.5) + effective_roundness * x_axis_A_outer_last_bevel_start;
            r_gon_parameter /= normalize_based_on_l_angle_bisector;
          }
          else {
            float spline_start_A_bevel_start = (1.0 - r_gon_roundness) * segment_divider_A_bevel_start;
            float normalize_based_on_l_angle_bisector = l_angle_bisector * rtan(bevel_start_A_angle_bisector) + spline_start_A_bevel_start * (0.5 * l_angle_bisector + 0.5) + r_gon_roundness * segment_divider_A_bevel_start;
            r_gon_parameter /= normalize_based_on_l_angle_bisector;
          }
        }
      }
      if (true) {
        max_unit_parameter = rtan(bevel_start_A_angle_bisector) + spline_start_A_bevel_start + r_gon_roundness * segment_divider_A_bevel_start;
      }
      return vec4(l_angle_bisector, r_gon_parameter, max_unit_parameter, segment_id * segment_divider_A_next_segment_divider + segment_divider_A_angle_bisector);
    }
    else {
      float nearest_segment_divider_SA_coord = segment_divider_A_coord - float(segment_divider_A_coord > segment_divider_A_angle_bisector) * segment_divider_A_next_segment_divider;
      float l_angle_bisector = 0.0;
      float r_gon_parameter = 0.0;
      float max_unit_parameter = 0.0;
      float l_circle_center = (1.0 - r_gon_roundness) / cos(segment_divider_A_angle_bisector);
      float l_coord_R_l_bevel_start = cos(nearest_segment_divider_SA_coord) * l_circle_center + sqrt(sqr(cos(nearest_segment_divider_SA_coord) * l_circle_center) + sqr(r_gon_roundness) - sqr(l_circle_center));
      l_angle_bisector = l_coord / l_coord_R_l_bevel_start;
      float spline_start_A_bevel_start = (1.0 - r_gon_roundness) * segment_divider_A_bevel_start;
      if (true) {
        float coord_A_bevel_start = segment_divider_A_bevel_start - abs(nearest_segment_divider_SA_coord);
        r_gon_parameter = l_coord * sin(bevel_start_A_angle_bisector);
        if (coord_A_bevel_start < spline_start_A_bevel_start) {
          r_gon_parameter += l_coord * cos(bevel_start_A_angle_bisector) * coord_A_bevel_start + 0.5 * (1.0 - l_coord * cos(bevel_start_A_angle_bisector)) * sqr(coord_A_bevel_start) / spline_start_A_bevel_start;
        }
        else {
          r_gon_parameter += spline_start_A_bevel_start * (0.5 * l_coord * cos(bevel_start_A_angle_bisector) - 0.5) + coord_A_bevel_start;
        }
        if (segment_divider_A_coord < segment_divider_A_angle_bisector) {
          r_gon_parameter *= -1.0;
        }
        if (normalize_r_gon_parameter) {
          float normalize_based_on_l_angle_bisector = l_angle_bisector * rtan(bevel_start_A_angle_bisector) + spline_start_A_bevel_start * (0.5 * l_angle_bisector + 0.5) + r_gon_roundness * segment_divider_A_bevel_start;
          float normalize_based_on_l_coord = l_coord * sin(bevel_start_A_angle_bisector) + spline_start_A_bevel_start * (0.5 * l_coord * cos(bevel_start_A_angle_bisector) + 0.5) + r_gon_roundness * segment_divider_A_bevel_start;
          r_gon_parameter /= mix(normalize_based_on_l_angle_bisector, normalize_based_on_l_coord, coord_A_bevel_start / segment_divider_A_bevel_start);
        }
      }
      if (true) {
        max_unit_parameter = rtan(bevel_start_A_angle_bisector) + spline_start_A_bevel_start + r_gon_roundness * segment_divider_A_bevel_start;
      }
      return vec4(l_angle_bisector, r_gon_parameter, max_unit_parameter, segment_id * segment_divider_A_next_segment_divider + segment_divider_A_angle_bisector);
    }
  }
  else {
    float inner_last_bevel_start_A_last_angle_bisector = last_angle_bisector_A_x_axis - inner_last_bevel_start_A_x_axis;
    if ((x_axis_A_coord >= TWO_PI - last_segment_divider_A_x_axis + inner_last_bevel_start_A_x_axis) && (x_axis_A_coord < TWO_PI - inner_last_bevel_start_A_x_axis)) {
      float l_angle_bisector = 0.0;
      float r_gon_parameter = 0.0;
      float max_unit_parameter = 0.0;
      float l_angle_bisector_R_l_last_angle_bisector = cos(segment_divider_A_angle_bisector) / cos(last_angle_bisector_A_x_axis);
      float l_last_angle_bisector = l_coord * cos(last_angle_bisector_A_x_axis - segment_divider_A_coord);
      l_angle_bisector = l_angle_bisector_R_l_last_angle_bisector * l_last_angle_bisector;
      float spline_start_A_bevel_start = (1.0 - r_gon_roundness) * inner_last_bevel_start_A_x_axis;
      if (true) {
        r_gon_parameter = l_angle_bisector_R_l_last_angle_bisector * l_last_angle_bisector * rtan(abs(last_angle_bisector_A_x_axis - segment_divider_A_coord));
        if (segment_divider_A_coord < last_angle_bisector_A_x_axis) {
          r_gon_parameter *= -1.0;
        }
        if (normalize_r_gon_parameter) {
          float normalize_based_on_l_l_angle_bisector = l_angle_bisector_R_l_last_angle_bisector * (l_last_angle_bisector * rtan(inner_last_bevel_start_A_last_angle_bisector) + spline_start_A_bevel_start * (0.5 * l_last_angle_bisector + 0.5) + r_gon_roundness * inner_last_bevel_start_A_x_axis);
          r_gon_parameter /= normalize_based_on_l_l_angle_bisector;
        }
      }
      if (true) {
        max_unit_parameter = rtan(inner_last_bevel_start_A_last_angle_bisector) + l_angle_bisector_R_l_last_angle_bisector * (spline_start_A_bevel_start * ((0.5 / l_angle_bisector_R_l_last_angle_bisector) + 0.5) + r_gon_roundness * inner_last_bevel_start_A_x_axis);
      }
      return vec4(l_angle_bisector, r_gon_parameter, max_unit_parameter, segment_id * segment_divider_A_next_segment_divider + last_angle_bisector_A_x_axis);
    }
    else {
      float nearest_segment_divider_MSA_coord = atan(coord.y, coord.x);
      if ((x_axis_A_coord >= TWO_PI - last_segment_divider_A_x_axis - x_axis_A_outer_last_bevel_start) && (x_axis_A_coord < TWO_PI - last_angle_bisector_A_x_axis)) {
        nearest_segment_divider_MSA_coord += last_segment_divider_A_x_axis;
        nearest_segment_divider_MSA_coord *= -1.0;
      }
      float l_angle_bisector = 0.0;
      float r_gon_parameter = 0.0;
      float max_unit_parameter = 0.0;
      float x_axis_A_angle_bisector = 0.0;
      float l_coord_R_l_last_angle_bisector = sin(nearest_segment_divider_MSA_coord) * last_circle_center.y + cos(nearest_segment_divider_MSA_coord) * last_circle_center.x + sqrt(sqr(sin(nearest_segment_divider_MSA_coord) * last_circle_center.y + cos(nearest_segment_divider_MSA_coord) * last_circle_center.x) + sqr(l_last_circle_radius) - sqr(last_circle_center.x) - sqr(last_circle_center.y));
      float l_angle_bisector_R_l_last_angle_bisector = cos(segment_divider_A_angle_bisector) / cos(last_angle_bisector_A_x_axis);
      float l_last_angle_bisector = l_coord / l_coord_R_l_last_angle_bisector;
      l_angle_bisector = l_angle_bisector_R_l_last_angle_bisector * l_last_angle_bisector;
      if (nearest_segment_divider_MSA_coord < 0.0) {
        float spline_start_A_bevel_start = (1.0 - r_gon_roundness) * inner_last_bevel_start_A_x_axis;
        if (true) {
          float coord_A_bevel_start = inner_last_bevel_start_A_x_axis - abs(nearest_segment_divider_MSA_coord);
          r_gon_parameter = l_angle_bisector_R_l_last_angle_bisector * l_coord * sin(inner_last_bevel_start_A_last_angle_bisector);
          if (coord_A_bevel_start < spline_start_A_bevel_start) {
            r_gon_parameter += l_angle_bisector_R_l_last_angle_bisector * (l_coord * cos(inner_last_bevel_start_A_last_angle_bisector) * coord_A_bevel_start + 0.5 * (1.0 - l_coord * cos(inner_last_bevel_start_A_last_angle_bisector)) * sqr(coord_A_bevel_start) / spline_start_A_bevel_start);
          }
          else {
            r_gon_parameter += l_angle_bisector_R_l_last_angle_bisector * (spline_start_A_bevel_start * (0.5 * l_coord * cos(inner_last_bevel_start_A_last_angle_bisector) - 0.5) + coord_A_bevel_start);
          }
          if (segment_divider_A_coord < last_angle_bisector_A_x_axis) {
            r_gon_parameter *= -1.0;
          }
          if (normalize_r_gon_parameter) {
            float normalize_based_on_l_l_angle_bisector = l_last_angle_bisector * rtan(inner_last_bevel_start_A_last_angle_bisector) + spline_start_A_bevel_start * (0.5 * l_last_angle_bisector + 0.5) + r_gon_roundness * inner_last_bevel_start_A_x_axis;
            float normalize_based_on_l_coord = l_coord * sin(inner_last_bevel_start_A_last_angle_bisector) + spline_start_A_bevel_start * (0.5 * l_coord * cos(inner_last_bevel_start_A_last_angle_bisector) + 0.5) + r_gon_roundness * inner_last_bevel_start_A_x_axis;
            r_gon_parameter /= l_angle_bisector_R_l_last_angle_bisector * mix(normalize_based_on_l_l_angle_bisector, normalize_based_on_l_coord, coord_A_bevel_start / inner_last_bevel_start_A_x_axis);
          }
        }
        if (true) {
          max_unit_parameter = rtan(inner_last_bevel_start_A_last_angle_bisector) + l_angle_bisector_R_l_last_angle_bisector * (spline_start_A_bevel_start * ((0.5 / l_angle_bisector_R_l_last_angle_bisector) + 0.5) + r_gon_roundness * inner_last_bevel_start_A_x_axis);
        }
        x_axis_A_angle_bisector = segment_id * segment_divider_A_next_segment_divider + last_angle_bisector_A_x_axis;
      }
      else {
        float effective_roundness = 1.0 - rtan(segment_divider_A_angle_bisector - x_axis_A_outer_last_bevel_start) / rtan(segment_divider_A_angle_bisector);
        float spline_start_outer_last_bevel_start = (1.0 - effective_roundness) * x_axis_A_outer_last_bevel_start;
        if (true) {
          float coord_A_bevel_start = x_axis_A_outer_last_bevel_start - abs(nearest_segment_divider_MSA_coord);
          r_gon_parameter = l_coord * sin(outer_last_bevel_start_A_angle_bisector);
          if (coord_A_bevel_start < spline_start_outer_last_bevel_start) {
            r_gon_parameter += l_coord * cos(outer_last_bevel_start_A_angle_bisector) * coord_A_bevel_start + 0.5 * (1.0 - l_coord * cos(outer_last_bevel_start_A_angle_bisector)) * sqr(coord_A_bevel_start) / spline_start_outer_last_bevel_start;
          }
          else {
            r_gon_parameter += spline_start_outer_last_bevel_start * (0.5 * l_coord * cos(outer_last_bevel_start_A_angle_bisector) - 0.5) + coord_A_bevel_start;
          }
          if (segment_divider_A_coord < segment_divider_A_angle_bisector) {
            r_gon_parameter *= -1.0;
          }
          if (normalize_r_gon_parameter) {
            float normalize_based_on_l_angle_bisector = l_angle_bisector * rtan(outer_last_bevel_start_A_angle_bisector) + spline_start_outer_last_bevel_start * (0.5 * l_angle_bisector + 0.5) + effective_roundness * x_axis_A_outer_last_bevel_start;
            float normalize_based_on_l_coord = l_coord * sin(outer_last_bevel_start_A_angle_bisector) + spline_start_outer_last_bevel_start * (0.5 * l_coord * cos(outer_last_bevel_start_A_angle_bisector) + 0.5) + effective_roundness * x_axis_A_outer_last_bevel_start;
            r_gon_parameter /= mix(normalize_based_on_l_angle_bisector, normalize_based_on_l_coord, coord_A_bevel_start / x_axis_A_outer_last_bevel_start);
          }
        }
        if (true) {
          float bevel_start_A_angle_bisector = segment_divider_A_angle_bisector - segment_divider_A_bevel_start;
          float spline_start_A_bevel_start = (1.0 - r_gon_roundness) * segment_divider_A_bevel_start;
          max_unit_parameter = rtan(bevel_start_A_angle_bisector) + spline_start_A_bevel_start + r_gon_roundness * segment_divider_A_bevel_start;
        }
        x_axis_A_angle_bisector = segment_id * segment_divider_A_next_segment_divider + segment_divider_A_angle_bisector;
      }
      return vec4( l_angle_bisector, r_gon_parameter, max_unit_parameter, x_axis_A_angle_bisector);
    }
  }
}
vec4 calculate_out_variables(bool calculate_r_gon_parameter_field, bool calculate_max_unit_parameter, bool normalize_r_gon_parameter, float r_gon_sides, float r_gon_roundness, vec2 coord) {
  float l_coord = sqrt(sqr(coord.x) + sqr(coord.y));
  vec4 out_variables;
  if (fract(r_gon_sides) == 0.0) {
    float x_axis_A_coord = atan(coord.y, coord.x) + float(coord.y < 0.0) * TWO_PI;
    float segment_divider_A_angle_bisector = PI / r_gon_sides;
    float segment_divider_A_next_segment_divider = 2.0 * segment_divider_A_angle_bisector;
    float segment_id = floor(x_axis_A_coord / segment_divider_A_next_segment_divider);
    float segment_divider_A_coord = x_axis_A_coord - segment_id * segment_divider_A_next_segment_divider;
    if (r_gon_roundness == 0.0) {
      float l_angle_bisector = 0.0;
      float r_gon_parameter = 0.0;
      float max_unit_parameter = 0.0;
      l_angle_bisector = l_coord * cos(segment_divider_A_angle_bisector - segment_divider_A_coord);
      if (true) {
        r_gon_parameter = l_angle_bisector * rtan(abs(segment_divider_A_angle_bisector - segment_divider_A_coord));
        if (segment_divider_A_coord < segment_divider_A_angle_bisector) {
          r_gon_parameter *= -1.0;
        }
        if (normalize_r_gon_parameter && (r_gon_sides != 2.0)) {
          r_gon_parameter /= l_angle_bisector * rtan(segment_divider_A_angle_bisector);
        }
      }
      if (true) {
        max_unit_parameter = (r_gon_sides != 2.0) ? rtan(segment_divider_A_angle_bisector) : 0.0;
      }
      out_variables = vec4(l_angle_bisector, r_gon_parameter, max_unit_parameter, segment_id * segment_divider_A_next_segment_divider + segment_divider_A_angle_bisector);
    }
    else if (r_gon_roundness == 1.0) {
      float r_gon_parameter = 0.0;
      if (true) {
        r_gon_parameter = abs(segment_divider_A_angle_bisector - segment_divider_A_coord);
        if (segment_divider_A_coord < segment_divider_A_angle_bisector) {
          r_gon_parameter *= -1.0;
        }
        if (normalize_r_gon_parameter) {
          r_gon_parameter /= segment_divider_A_angle_bisector;
        }
      }
      out_variables = vec4(l_coord, r_gon_parameter, segment_divider_A_angle_bisector, segment_id * segment_divider_A_next_segment_divider + segment_divider_A_angle_bisector);
    }
    else {
      float segment_divider_A_bevel_start = segment_divider_A_angle_bisector - atan((1.0 - r_gon_roundness) * rtan(segment_divider_A_angle_bisector));
      float bevel_start_A_angle_bisector = segment_divider_A_angle_bisector - segment_divider_A_bevel_start;
      if ((segment_divider_A_coord >= segment_divider_A_next_segment_divider - segment_divider_A_bevel_start) || (segment_divider_A_coord < segment_divider_A_bevel_start)) {
        float nearest_segment_divider_SA_coord = segment_divider_A_coord - float(segment_divider_A_coord > segment_divider_A_angle_bisector) * segment_divider_A_next_segment_divider;
        float l_angle_bisector = 0.0;
        float r_gon_parameter = 0.0;
        float max_unit_parameter = 0.0;
        float l_circle_center = (1.0 - r_gon_roundness) / cos(segment_divider_A_angle_bisector);
        float l_coord_R_l_bevel_start = cos(nearest_segment_divider_SA_coord) * l_circle_center + sqrt(sqr(cos(nearest_segment_divider_SA_coord) * l_circle_center) + sqr(r_gon_roundness) - sqr(l_circle_center));
        l_angle_bisector = l_coord / l_coord_R_l_bevel_start;
        float spline_start_A_bevel_start = (1.0 - r_gon_roundness) * segment_divider_A_bevel_start;
        if (true) {
          float coord_A_bevel_start = segment_divider_A_bevel_start - abs(nearest_segment_divider_SA_coord);
          r_gon_parameter = l_coord * sin(bevel_start_A_angle_bisector);
          if (coord_A_bevel_start < spline_start_A_bevel_start) {
            r_gon_parameter += l_coord * cos(bevel_start_A_angle_bisector) * coord_A_bevel_start + 0.5 * (1.0 - l_coord * cos(bevel_start_A_angle_bisector)) * sqr(coord_A_bevel_start) / spline_start_A_bevel_start;
          }
          else {
            r_gon_parameter += spline_start_A_bevel_start * (0.5 * l_coord * cos(bevel_start_A_angle_bisector) - 0.5) + coord_A_bevel_start;
          }
          if (segment_divider_A_coord < segment_divider_A_angle_bisector) {
            r_gon_parameter *= -1.0;
          }
          if (normalize_r_gon_parameter) {
            float normalize_based_on_l_angle_bisector = l_angle_bisector * rtan(bevel_start_A_angle_bisector) + spline_start_A_bevel_start * (0.5 * l_angle_bisector + 0.5) + r_gon_roundness * segment_divider_A_bevel_start;
            float normalize_based_on_l_coord = l_coord * sin(bevel_start_A_angle_bisector) + spline_start_A_bevel_start * (0.5 * l_coord * cos(bevel_start_A_angle_bisector) + 0.5) + r_gon_roundness * segment_divider_A_bevel_start;
            r_gon_parameter /= mix(normalize_based_on_l_angle_bisector, normalize_based_on_l_coord, coord_A_bevel_start / segment_divider_A_bevel_start);
          }
        }
        if (true) {
          max_unit_parameter = rtan(bevel_start_A_angle_bisector) + spline_start_A_bevel_start + r_gon_roundness * segment_divider_A_bevel_start;
        }
        out_variables = vec4(l_angle_bisector, r_gon_parameter, max_unit_parameter, segment_id * segment_divider_A_next_segment_divider + segment_divider_A_angle_bisector);
      }
      else {
        float l_angle_bisector = 0.0;
        float r_gon_parameter = 0.0;
        float max_unit_parameter = 0.0;
        l_angle_bisector = l_coord * cos(segment_divider_A_angle_bisector - segment_divider_A_coord);
        float spline_start_A_bevel_start = (1.0 - r_gon_roundness) * segment_divider_A_bevel_start;
        if (true) {
          r_gon_parameter = l_angle_bisector * rtan(abs(segment_divider_A_angle_bisector - segment_divider_A_coord));
          if (segment_divider_A_coord < segment_divider_A_angle_bisector) {
            r_gon_parameter *= -1.0;
          }
          if (normalize_r_gon_parameter) {
            float normalize_based_on_l_angle_bisector = l_angle_bisector * rtan(bevel_start_A_angle_bisector) + spline_start_A_bevel_start * (0.5 * l_angle_bisector + 0.5) + r_gon_roundness * segment_divider_A_bevel_start;
            r_gon_parameter /= normalize_based_on_l_angle_bisector;
          }
        }
        if (true) {
          max_unit_parameter = rtan(bevel_start_A_angle_bisector) + spline_start_A_bevel_start + r_gon_roundness * segment_divider_A_bevel_start;
        }
        out_variables = vec4(l_angle_bisector, r_gon_parameter, max_unit_parameter, segment_id * segment_divider_A_next_segment_divider + segment_divider_A_angle_bisector);
      }
    }
  }
  else {
    if (r_gon_roundness == 0.0) {
      float x_axis_A_coord = atan(coord.y, coord.x) + float(coord.y < 0.0) * TWO_PI;
      float segment_divider_A_angle_bisector = PI / r_gon_sides;
      float segment_divider_A_next_segment_divider = 2.0 * segment_divider_A_angle_bisector;
      float segment_id = floor(x_axis_A_coord / segment_divider_A_next_segment_divider);
      float segment_divider_A_coord = x_axis_A_coord - segment_id * segment_divider_A_next_segment_divider;
      float last_angle_bisector_A_x_axis = PI - floor(r_gon_sides) * segment_divider_A_angle_bisector;
      float last_segment_divider_A_x_axis = 2.0 * last_angle_bisector_A_x_axis;
      if (x_axis_A_coord < TWO_PI - last_segment_divider_A_x_axis) {
        float l_angle_bisector = 0.0;
        float r_gon_parameter = 0.0;
        float max_unit_parameter = 0.0;
        l_angle_bisector = l_coord * cos(segment_divider_A_angle_bisector - segment_divider_A_coord);
        if (true) {
          r_gon_parameter = l_angle_bisector * rtan(abs(segment_divider_A_angle_bisector - segment_divider_A_coord));
          if (segment_divider_A_coord < segment_divider_A_angle_bisector) {
            r_gon_parameter *= -1.0;
          }
          if (normalize_r_gon_parameter) {
            r_gon_parameter /= l_angle_bisector * rtan(segment_divider_A_angle_bisector);
          }
        }
        if (true) {
          max_unit_parameter = rtan(segment_divider_A_angle_bisector);
        }
        out_variables = vec4(l_angle_bisector, r_gon_parameter, max_unit_parameter, segment_id * segment_divider_A_next_segment_divider + segment_divider_A_angle_bisector);
      }
      else {
        float l_angle_bisector = 0.0;
        float r_gon_parameter = 0.0;
        float max_unit_parameter = 0.0;
        float l_angle_bisector_R_l_last_angle_bisector = cos(segment_divider_A_angle_bisector) / cos(last_angle_bisector_A_x_axis);
        float l_last_angle_bisector = l_coord * cos(last_angle_bisector_A_x_axis - segment_divider_A_coord);
        l_angle_bisector = l_angle_bisector_R_l_last_angle_bisector * l_last_angle_bisector;
        if (true) {
          r_gon_parameter = l_angle_bisector_R_l_last_angle_bisector * l_last_angle_bisector * rtan(abs(last_angle_bisector_A_x_axis - segment_divider_A_coord));
          if (segment_divider_A_coord < last_angle_bisector_A_x_axis) {
            r_gon_parameter *= -1.0;
          }
          if (normalize_r_gon_parameter) {
            r_gon_parameter /= l_angle_bisector_R_l_last_angle_bisector * l_last_angle_bisector * rtan(last_angle_bisector_A_x_axis);
          }
        }
        if (true) {
          max_unit_parameter = rtan(last_angle_bisector_A_x_axis);
        }
        out_variables = vec4(l_angle_bisector, r_gon_parameter, max_unit_parameter, segment_id * segment_divider_A_next_segment_divider + last_angle_bisector_A_x_axis);
      }
    }
    else {
      out_variables = calculate_out_variables_irregular_circular(calculate_r_gon_parameter_field, calculate_max_unit_parameter, normalize_r_gon_parameter, r_gon_sides, r_gon_roundness, coord, l_coord);
    }
  }
  if ((coord.x == 0.0) && (coord.y == 0.0)) {
    out_variables.y = 0.0;
  }
  if (normalize_r_gon_parameter) {
    out_variables.y = 0.5 * out_variables.y + 0.5;
  }
  else {
    out_variables.x -= 1.0;
  }
  return out_variables;
}
float calculate_out_segment_id(float r_gon_sides, vec2 coord) {
  return floor(r_gon_sides * ((atan(coord.y, coord.x) / TWO_PI) + float(coord.y < 0.0)));
}
#endif
