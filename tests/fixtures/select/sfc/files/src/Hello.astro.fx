---
import { greet } from "./greet";

interface Props {
  name: string;
}
const { name } = Astro.props;
---
<p>{greet(name)}</p>
