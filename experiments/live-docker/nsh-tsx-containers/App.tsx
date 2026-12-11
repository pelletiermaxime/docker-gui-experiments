import { computed, effect, List, mount, signal, Text, untracked, View } from "nsh";
import { Button, Input } from "nsh/base";
import { Window } from "nsh/desktop";
import { Docker } from "ferrydock/docker";

type Container = { name: string; image: string; state: string; status: string };
type Searchable = Container & { search: string[] };

const title = "FerryDock · Live NSH TSX";
const rowHeight = 32;
const columns = [220, 300, 100, 280] as const;
const rowStyle = {
  height: rowHeight,
  flexShrink: 0,
  flexDirection: "row",
  alignItems: "center",
  paddingHorizontal: 8,
} as const;

function Cell(props: { width: number; children: string }) {
  return (
    <Text style={{ width: props.width, flexShrink: 0, paddingRight: 10, fontSize: 14, color: "#e5ebee", numberOfLines: 1 }}>
      {props.children}
    </Text>
  );
}

function Containers() {
  const rows = signal<Searchable[]>([]);
  const query = signal("");
  const busy = signal(false);
  const error = signal("");
  const visible = computed(() => {
    const needle = query().trim().toLowerCase();
    return rows().filter((row) => row.search.some((value) => value.includes(needle)));
  });

  async function refresh() {
    if (busy()) return;
    busy.set(true);
    error.set("");
    try {
      const data: Container[] = await Docker.list();
      rows.set(data.map((row) => ({ ...row, search: [row.name, row.image, row.state].map((value) => value.toLowerCase()) })));
    } catch (err) {
      error.set(err instanceof Error ? err.message : String(err));
    } finally {
      busy.set(false);
    }
  }

  effect(() => {
    // Start once after mounting, without making the effect depend on busy().
    untracked(() => { void refresh(); });
  });

  return (
    <View style={{ flex: 1, padding: 24, gap: 10, backgroundColor: "#171d21" }}>
      <View style={{ height: 34, flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
        <Text style={{ fontSize: 26, color: "#fff" }}>Containers</Text>
        <Text style={{ color: "#a0b5be" }}>TSX · NSH · Bollard</Text>
      </View>
      <View style={{ height: 36, flexDirection: "row", gap: 12 }}>
        <Input
          style={{ flex: 1, paddingHorizontal: 10, borderRadius: 5, backgroundColor: "#242e35", color: "#fff", fontSize: 14 }}
          accessibilityLabel="Container search"
          placeholder="Search name, image, state…"
          value={query()}
          onChange={({ value }) => query.set(value)}
        />
        <Button
          style={{ width: 108, alignItems: "center", justifyContent: "center", borderRadius: 5, backgroundColor: "#2a414c" }}
          accessibilityLabel="Refresh"
          disabled={busy()}
          disabledStyle={{ opacity: 0.5 }}
          onPress={() => void refresh()}
        >
          <Text style={{ color: "#fff" }}>Refresh</Text>
        </Button>
      </View>
      <Text style={{ fontSize: 14, color: "#aebec2" }}>
        {busy() ? "Loading…" : `${visible().length} / ${rows().length} containers · all states · live Bollard API`}
      </Text>
      {error() ? <Text style={{ fontSize: 14, color: "#ffa4a4" }}>{error()}</Text> : null}
      <View style={{ flex: 1 }}>
        <View style={{ ...rowStyle, backgroundColor: "#253039" }}>
          <Cell width={columns[0]}>Name</Cell>
          <Cell width={columns[1]}>Image</Cell>
          <Cell width={columns[2]}>State</Cell>
          <Cell width={columns[3]}>Status</Cell>
        </View>
        <List each={visible()} estimatedItemSize={rowHeight} style={{ flex: 1 }}>
          {(row, index) => (
            <View style={{ ...rowStyle, backgroundColor: index() % 2 === 0 ? "#1c2429" : "#20292e" }}>
              <Cell width={columns[0]}>{row().name}</Cell>
              <Cell width={columns[1]}>{row().image}</Cell>
              <Cell width={columns[2]}>{row().state}</Cell>
              <Cell width={columns[3]}>{row().status}</Cell>
            </View>
          )}
        </List>
      </View>
    </View>
  );
}

mount(() => <Window id="main" title={title}>{Containers}</Window>);
