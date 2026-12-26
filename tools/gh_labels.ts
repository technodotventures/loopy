const [repo, file] = Bun.argv.slice(2);
if (!repo || !file) throw new Error("Expected OWNER/REPO and a labels YAML file");

const labels = Bun.YAML.parse(await Bun.file(file).text());
if (!Array.isArray(labels) || !labels.length) throw new Error("Expected a list of labels");
const names = new Set<string>();
for (const { name, color, description } of labels) {
  if (typeof name !== "string" || !name.trim() || names.has(name.toLowerCase()) ||
      typeof color !== "string" || !/^[0-9a-f]{6}$/i.test(color) || typeof description !== "string") {
    throw new Error("Invalid or duplicate label in " + file);
  }
  names.add(name.toLowerCase());
}

for (const { name, color, description } of labels) {
  await Bun.$`gh label create ${name} --repo ${repo} --color ${color} --description ${description} --force`;
}
