export const CITIES = [
  'Bengaluru',
  'Mumbai',
  'Delhi',
  'Hyderabad',
  'Pune',
  'Chennai',
]

export const DIET_OPTIONS = [
  { value: 'veg', label: 'Vegetarian' },
  { value: 'nonveg', label: 'Non-vegetarian' },
  { value: 'jain', label: 'Jain' },
  { value: 'eggetarian', label: 'Eggetarian' },
]

export const ALLERGEN_OPTIONS = [
  { value: 'dairy', label: 'Dairy' },
  { value: 'gluten', label: 'Gluten' },
  { value: 'soy', label: 'Soy' },
  { value: 'peanut', label: 'Peanut' },
  { value: 'tree_nut', label: 'Tree Nut' },
  { value: 'egg', label: 'Egg' },
  { value: 'shellfish', label: 'Shellfish' },
]

export const TOOL_LABELS = {
  search_restaurants: 'Finding suitable restaurants',
  get_menu: 'Checking restaurant menu',
  add_to_cart: 'Adding your selected dish',
  view_cart: 'Checking your cart',
  update_cart_item: 'Updating quantity',
  remove_from_cart: 'Removing item',
  clear_cart: 'Clearing your cart',
  preview_order: 'Preparing your order preview',
  place_order: 'Placing your confirmed order',
  track_order: 'Checking your order status',
  cancel_order: 'Cancelling your order',
}

export const ORDER_STAGES = [
  { key: 'PLACED', label: 'Placed' },
  { key: 'ACCEPTED', label: 'Accepted' },
  { key: 'PREPARING', label: 'Preparing' },
  { key: 'OUT_FOR_DELIVERY', label: 'Out for delivery' },
  { key: 'DELIVERED', label: 'Delivered' },
]

export const STARTER_PROMPTS = [
  'Order spicy vegetarian food under ₹300, no peanuts.',
  'Find Jain food that arrives within 30 minutes.',
  'Find something under ₹400 with high ratings.',
  'Where is my latest order?',
]
