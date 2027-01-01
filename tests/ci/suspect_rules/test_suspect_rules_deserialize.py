"""Cross-language unsafe deserialization detection (card 1709).

Verifies positive hits and safe-loader negatives across Python, JS/TS, Java,
PHP, Ruby, C#/.NET, Go, and Rust.
"""
from __future__ import annotations

import pytest

from rco.ci import suspects


def _fired(path: str, text: str) -> set[str]:
    return {h.rule for h in suspects.scan_text(path, text, False)}


@pytest.mark.parametrize("path,line", [
    # Python
    ("app/a.py", "obj = pickle.loads(raw)\n"),
    ("app/a.py", "obj = pickle.load(fp)\n"),
    ("app/a.py", "obj = cPickle.loads(raw)\n"),
    ("app/a.py", "obj = _pickle.loads(raw)\n"),
    ("app/a.py", "obj = pickle.Unpickler(fp).load()\n"),
    ("app/a.py", "obj = dill.loads(raw)\n"),
    ("app/a.py", "obj = cloudpickle.loads(raw)\n"),
    ("app/a.py", "db = shelve.open(path)\n"),
    ("app/a.py", "code = marshal.loads(blob)\n"),
    ("app/a.py", "model = joblib.load(path)\n"),
    ("app/a.py", "ckpt = torch.load(path)\n"),
    ("app/a.py", "ckpt = torch.load(path, map_location='cpu', weights_only=False)\n"),
    ("app/a.py", "cfg = yaml.load(raw)\n"),
    ("app/a.py", "cfg = yaml.load(raw, Loader=yaml.Loader)\n"),
    ("app/a.py", "cfg = yaml.load(raw, Loader=yaml.UnsafeLoader)\n"),
    ("app/a.py", "cfg = yaml.unsafe_load(raw)\n"),
    ("app/a.py", "cfg = yaml.full_load(raw)\n"),
    ("app/a.py", "docs = list(yaml.load_all(raw))\n"),
    # JavaScript / TypeScript
    ("web/a.js", "const serialize = require('node-serialize');\n"),
    ("web/a.ts", "import serialize from 'node-serialize';\n"),
    ("web/a.js", "const obj = serialize.unserialize(payload);\n"),
    ("web/a.js", "const cfg = jsyaml.load(raw);\n"),
    ("web/a.ts", "const cfg = jsYaml.load(raw);\n"),
    ("web/a.js", "const cfg = yaml.load(raw, { schema: yaml.DEFAULT_FULL_SCHEMA });\n"),
    # Java
    ("src/A.java", "Object o = new ObjectInputStream(in).readObject();\n"),
    ("src/A.java", "Object o = new XMLDecoder(in).readObject();\n"),
    ("src/A.java", "XStream xs = new XStream();\n"),
    ("src/A.java", "Object o = xstream.fromXML(xml);\n"),
    ("src/A.java", "mapper.enableDefaultTyping();\n"),
    ("src/A.java", "mapper.activateDefaultTyping(ptv, ObjectMapper.DefaultTyping.NON_FINAL);\n"),
    ("src/A.java", "ParserConfig.getGlobalInstance().setAutoTypeSupport(true);\n"),
    ("src/A.java", "Object o = JSON.parseObject(raw, Object.class, Feature.SupportAutoType);\n"),
    # PHP
    ("web/a.php", "<?php $obj = unserialize($payload);\n"),
    ("web/a.php", "<?php $obj = maybe_unserialize($meta);\n"),
    # Ruby
    ("app/a.rb", "obj = Marshal.load(raw)\n"),
    ("app/a.rb", "obj = Marshal.restore(raw)\n"),
    ("app/a.rb", "cfg = YAML.load(raw)\n"),
    ("app/a.rb", "cfg = YAML.load raw\n"),
    ("app/a.rb", "cfg = YAML.load_file(path)\n"),
    ("app/a.rb", "cfg = YAML.unsafe_load(raw)\n"),
    ("app/a.rb", "cfg = Psych.load(raw)\n"),
    # C# / .NET
    ("src/A.cs", "var bf = new BinaryFormatter();\n"),
    ("src/A.cs", "var sf = new SoapFormatter();\n"),
    ("src/A.cs", "var ndc = new NetDataContractSerializer();\n"),
    ("src/A.cs", "var lf = new LosFormatter();\n"),
    ("src/A.cs", "var osf = new ObjectStateFormatter();\n"),
    ("src/A.cs", "var jss = new JavaScriptSerializer(new SimpleTypeResolver());\n"),
    ("src/A.cs", "settings.TypeNameHandling = TypeNameHandling.All;\n"),
    ("src/A.cs", "settings.TypeNameHandling = TypeNameHandling.Auto;\n"),
    ("src/A.cs", "settings.TypeNameHandling = TypeNameHandling.Objects;\n"),
    ("src/A.cs", "settings.TypeNameHandling = TypeNameHandling.Arrays;\n"),
    # Rust
    ("src/lib.rs", "let v: Foo = unsafe { rkyv::from_bytes_unchecked(&buf) };\n"),
    ("src/lib.rs", "let a = unsafe { rkyv::archived_root::<Foo>(&buf) };\n"),
    ("src/lib.rs", "let a = unsafe { rkyv::access_unchecked::<ArchivedFoo>(&buf) };\n"),
])
def test_unsafe_deserialization_fires_across_languages(path: str, line: str) -> None:
    assert "deserialize" in _fired(path, line), (path, line)


@pytest.mark.parametrize("path,line", [
    # Python safe loaders
    ("app/a.py", "data = json.loads(raw)\n"),
    ("app/a.py", "data = json.load(fp)\n"),
    ("app/a.py", "cfg = yaml.safe_load(raw)\n"),
    ("app/a.py", "docs = list(yaml.safe_load_all(raw))\n"),
    ("app/a.py", "cfg = yaml.load(raw, Loader=yaml.SafeLoader)\n"),
    ("app/a.py", "cfg = yaml.load(raw, Loader=yaml.CSafeLoader)\n"),
    ("app/a.py", "cfg = yaml.load(raw, Loader=yaml.BaseLoader)\n"),
    ("app/a.py", "ckpt = torch.load(path, weights_only=True)\n"),
    ("app/a.py", "ckpt = torch.load(path, map_location='cpu', weights_only=True)\n"),
    ("app/a.py", "tensors = load_file(path)\n"),
    # JS/TS safe loaders
    ("web/a.js", "const data = JSON.parse(raw);\n"),
    ("web/a.ts", "const cfg = jsyaml.safeLoad(raw);\n"),
    # Java safe loaders
    ("src/A.java", "User u = mapper.readValue(json, User.class);\n"),
    ("src/A.java", "User u = gson.fromJson(json, User.class);\n"),
    # PHP safe loaders
    ("web/a.php", "<?php $data = json_decode($raw, true);\n"),
    ("web/a.php", "<?php $obj = unserialize($raw, ['allowed_classes' => false]);\n"),
    # Ruby safe loaders
    ("app/a.rb", "cfg = YAML.safe_load(raw)\n"),
    ("app/a.rb", "cfg = YAML.safe_load_file(path)\n"),
    ("app/a.rb", "cfg = Psych.safe_load(raw)\n"),
    ("app/a.rb", "data = JSON.parse(raw)\n"),
    # C# safe loaders
    ("src/A.cs", "var u = JsonSerializer.Deserialize<User>(json);\n"),
    ("src/A.cs", "var u = JsonConvert.DeserializeObject<User>(json);\n"),
    ("src/A.cs", "settings.TypeNameHandling = TypeNameHandling.None;\n"),
    # Go safe stdlib deserializers (no arbitrary code execution)
    ("pkg/a.go", "err := json.Unmarshal(raw, &cfg)\n"),
    ("pkg/a.go", "err := gob.NewDecoder(r).Decode(&cfg)\n"),
    # Rust safe deserializers
    ("src/lib.rs", "let cfg: Config = serde_json::from_str(&raw)?;\n"),
    ("src/lib.rs", "let cfg: Config = bincode::deserialize(&buf)?;\n"),
    ("src/lib.rs", "let cfg: Config = rkyv::from_bytes::<Config, rkyv::rancor::Error>(&buf)?;\n"),
    # Quoted table entry veto
    ("app/table.py", "NAMES = ['BinaryFormatter', 'ObjectInputStream', 'XMLDecoder']\n"),
])
def test_safe_deserialization_does_not_fire(path: str, line: str) -> None:
    assert "deserialize" not in _fired(path, line), (path, line)


def test_deserialize_is_deterministic() -> None:
    sample = "obj = joblib.load(p)\ncfg = yaml.load(raw)\n"
    assert suspects.scan_text("app/a.py", sample, False) == suspects.scan_text("app/a.py", sample, False)
