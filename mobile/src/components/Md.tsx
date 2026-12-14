import { View } from "react-native";
import { Text } from "./ui/text";
import { blocks } from "../calls";
import { isScript } from "../prep";

const runs = (t: string) => t.split(/(\*\*[^*]+\*\*)/).map((s, i) => (s.startsWith("**") && s.endsWith("**") && s.length > 4 ? <Text key={i} className="font-bold text-foreground">{s.slice(2, -2)}</Text> : s));

/** Briefs and prep packs: the small markdown subset from blocks(), set large enough to read at arm's length. */
export function Md({ md, size = 20, scriptSize }: { md: string; size?: number; scriptSize?: number }) {
  return (
    <View>
      {blocks(md).map((b, i) =>
        b.k === "li" ? <View key={i} className="mb-1 flex-row gap-2"><Text className="text-primary" style={{ fontSize: size, lineHeight: size * 1.4 }}>•</Text><Text className="flex-1 text-foreground" style={{ fontSize: size, lineHeight: size * 1.4 }}>{runs(b.t)}</Text></View>
        : b.k === "p" && scriptSize && isScript(b.t) ? <Text key={i} accessibilityLabel="Script" className="mb-4 text-foreground" style={{ fontSize: scriptSize, lineHeight: scriptSize * 1.5 }}>{b.t}</Text>
        : b.k === "p" ? <Text key={i} className="mb-2 text-foreground" style={{ fontSize: size, lineHeight: size * 1.4 }}>{runs(b.t)}</Text>
        : <Text key={i} className="mb-1 mt-3 font-semibold text-primary" style={{ fontSize: b.k === "h1" ? size * 1.6 : b.k === "h2" ? size * 1.3 : size * 1.05 }}>{runs(b.t)}</Text>)}
    </View>
  );
}
