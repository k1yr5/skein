use crate::math::add;
use crate::math::mul;

pub trait Priced {
    fn line_total(&self, qty: i32, price: i32) -> i32;
}

pub struct Checkout {
    pub fee: i32,
}

impl Checkout {
    pub fn new(fee: i32) -> Self {
        Checkout { fee }
    }

    pub fn total(&self, qty: i32, price: i32) -> i32 {
        self.line_total(qty, price)
    }
}

impl Priced for Checkout {
    fn line_total(&self, qty: i32, price: i32) -> i32 {
        add(mul(qty, price), self.fee)
    }
}

pub fn checkout(qty: i32, price: i32) -> i32 {
    let c = Checkout::new(5);
    c.total(qty, price)
}
