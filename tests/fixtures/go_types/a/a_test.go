package a

func helperT() *thing { return helper() }
func useT()           { helperT().self(); helper().self() }
