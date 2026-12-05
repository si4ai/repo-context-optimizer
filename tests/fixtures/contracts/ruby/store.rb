# A store of items.
class Store
  LIMIT = 3
  attr_reader :name
  # Get one item.
  def get(key)
    key
  end
  protected
  def tag
    @name
  end
end

# Open a store.
def open_store
  Store.new
end
