import { expect, test } from "vitest";
import { pieces } from "./formula";

const html = (t: string) => pieces(t).map((p) => (p.kind === "plain" ? p.text : `<${p.kind}>${p.text}</${p.kind}>`)).join("");

test.each([
  ["w^* = (X^T X)^-1 X^T y", "w<sup>*</sup> = (X<sup>T</sup> X)<sup>-1</sup> X<sup>T</sup> y"],
  ["w_(t+1) = w_t - α (∂L)/(∂w)", "w<sub>t+1</sub> = w<sub>t</sub> - α (∂L)/(∂w)"],
  ["‖ f_w(x_i) - y_i ‖_2^2", "‖ f<sub>w</sub>(x<sub>i</sub>) - y<sub>i</sub> ‖<sub>2</sub><sup>2</sup>"],
  ["D = {xᵢ, yᵢ}ᵢ=1^N", "D = {xᵢ, yᵢ}ᵢ=1<sup>N</sup>"],
  ["P = I^2 R and e^(x + 1)", "P = I<sup>2</sup> R and e<sup>x + 1</sup>"],
])("formula %s", (text, shown) => expect(html(text)).toBe(shown));

test.each(["set max_len and x_train to 5", "load my_file_2.txt", "a ^ b", "w* क्या है?", "", "snake_case_name", "__init__"])("left alone: %s", (text) => expect(html(text)).toBe(text));
