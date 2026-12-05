require_relative "store"
describe Store do
  it "gets" do
    open_store.get("k")
  end
end
