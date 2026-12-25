import { Fragment } from "react";
import { pieces } from "./formula";

/** Text from the notes or the tutor, with the powers and indexes of its formulas raised and lowered. */
export function Words({ of }: { of: string }) {
  return pieces(of).map((p, i) => p.kind === "sup" ? <sup key={i}>{p.text}</sup> : p.kind === "sub" ? <sub key={i}>{p.text}</sub> : <Fragment key={i}>{p.text}</Fragment>);
}
