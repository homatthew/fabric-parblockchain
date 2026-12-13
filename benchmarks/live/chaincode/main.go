package main

import (
	"fmt"
	"log"
	"strconv"

	"github.com/hyperledger/fabric-chaincode-go/v2/shim"
	"github.com/hyperledger/fabric-protos-go-apiv2/peer"
)

const openingBalance = 1000000

type smallBank struct{}

func (smallBank) Init(shim.ChaincodeStubInterface) *peer.Response {
	return shim.Success(nil)
}

func (smallBank) Invoke(stub shim.ChaincodeStubInterface) *peer.Response {
	operation, args := stub.GetFunctionAndParameters()
	if len(args) != 2 {
		return shim.Error("expected two accounts")
	}
	savings, checking, otherChecking := "s"+args[0], "c"+args[0], "c"+args[1]

	var err error
	switch operation {
	case "transact_savings":
		err = add(stub, savings, 1)
	case "deposit_checking":
		err = add(stub, checking, 1)
	case "send_payment":
		err = transfer(stub, checking, otherChecking)
	case "write_check":
		if _, err = balance(stub, savings); err == nil {
			err = add(stub, checking, -1)
		}
	case "amalgamate":
		if err = add(stub, savings, -1); err == nil {
			err = transfer(stub, checking, otherChecking)
		}
	case "query":
		if _, err = balance(stub, savings); err == nil {
			_, err = balance(stub, checking)
		}
	default:
		err = fmt.Errorf("unknown operation %q", operation)
	}
	if err != nil {
		return shim.Error(err.Error())
	}
	return shim.Success(nil)
}

func transfer(stub shim.ChaincodeStubInterface, from, to string) error {
	if err := add(stub, from, -1); err != nil {
		return err
	}
	return add(stub, to, 1)
}

func add(stub shim.ChaincodeStubInterface, key string, amount int) error {
	current, err := balance(stub, key)
	if err != nil {
		return err
	}
	return stub.PutState(key, []byte(strconv.Itoa(current+amount)))
}

func balance(stub shim.ChaincodeStubInterface, key string) (int, error) {
	value, err := stub.GetState(key)
	if err != nil {
		return 0, err
	}
	if value == nil {
		return openingBalance, nil
	}
	return strconv.Atoi(string(value))
}

func main() {
	if err := shim.Start(smallBank{}); err != nil {
		log.Fatal(err)
	}
}
