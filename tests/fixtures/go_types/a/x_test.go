package a_test

import "example.com/types/a"

func helper() a.T2 { return a.T2{} }
func use()         { helper().Do(); a.T2{}.Do().Do() }
