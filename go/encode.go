package xpt

import (
	"encoding/base64"
	"encoding/json"
	"fmt"
	"go/token"
	"math"
	"reflect"
	"sort"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"
)

// encoder writes a value as the tagged JSON that xpt reads. pkg is the import path of the
// test, whose types need no qualifier.
type encoder struct {
	pkg    string
	active map[uintptr]bool
}

type unsupportedError struct{ path, reason string }

func (e unsupportedError) Error() string {
	return e.path + " " + e.reason + "; xpt cannot record it. Expect a field of it or a plain copy instead."
}

var timeType = reflect.TypeFor[time.Time]()

func encode[T any](value T, pkg string) (json.RawMessage, error) {
	e := encoder{pkg: pkg, active: map[uintptr]bool{}}
	v := reflect.ValueOf(&value).Elem()
	out, err := e.value(v, "value", false)
	return json.RawMessage(out), err
}

// value encodes v. boxed means its static type is an interface, so a literal must name its
// type where an untyped constant would become another one.
func (e encoder) value(v reflect.Value, path string, boxed bool) (string, error) {
	switch v.Kind() {
	case reflect.Bool:
		return e.scalar(v, strconv.FormatBool(v.Bool()), path, boxed, reflect.TypeFor[bool]())
	case reflect.Int, reflect.Int8, reflect.Int16, reflect.Int32, reflect.Int64:
		return e.scalar(v, strconv.FormatInt(v.Int(), 10), path, boxed, reflect.TypeFor[int]())
	case reflect.Uint, reflect.Uint8, reflect.Uint16, reflect.Uint32, reflect.Uint64, reflect.Uintptr:
		return e.scalar(v, strconv.FormatUint(v.Uint(), 10), path, boxed, nil)
	case reflect.Float32, reflect.Float64:
		if v.Type() != reflect.TypeFor[float64]() && (math.IsNaN(v.Float()) || math.IsInf(v.Float(), 0)) {
			return "", unsupportedError{path, fmt.Sprintf("is %v in a %s", v.Float(), v.Type())}
		}
		if v.Kind() == reflect.Float32 {
			return e.scalar(v, float(v.Float(), 32), path, boxed, nil)
		}
		return e.scalar(v, float(v.Float(), 64), path, boxed, reflect.TypeFor[float64]())
	case reflect.String:
		if !utf8.ValidString(v.String()) {
			return "", unsupportedError{path, "is a string that is not UTF-8"}
		}
		return e.scalar(v, string(quoted(v.String())), path, boxed, reflect.TypeFor[string]())
	case reflect.Interface:
		if v.IsNil() {
			return "null", nil
		}
		return e.value(v.Elem(), path, true)
	case reflect.Slice, reflect.Array:
		return e.list(v, path, boxed)
	case reflect.Map:
		return e.dict(v, path, boxed)
	case reflect.Struct:
		return e.fields(v, "", path)
	case reflect.Pointer:
		return e.pointer(v, path, boxed)
	}
	return "", unsupportedError{path, "is a " + v.Type().String()}
}

func (e encoder) scalar(v reflect.Value, text, path string, boxed bool, untyped reflect.Type) (string, error) {
	if !boxed || v.Type() == untyped {
		return text, nil
	}
	name, err := e.typeName(v.Type(), path)
	return tagged(name, text), err
}

func (e encoder) list(v reflect.Value, path string, boxed bool) (string, error) {
	if v.Kind() == reflect.Slice && v.IsNil() {
		return e.none(v, path, boxed)
	}
	name, err := e.typeName(v.Type(), path)
	if err != nil {
		return "", err
	}
	if v.Kind() == reflect.Slice && v.Type().Elem().Kind() == reflect.Uint8 {
		return tagged(name, `{"bytes":"`+base64.StdEncoding.EncodeToString(v.Bytes())+`"}`), nil
	}
	if v.Kind() == reflect.Slice && v.Len() > 0 {
		leave, err := e.enter(v.Pointer(), path)
		if err != nil {
			return "", err
		}
		defer leave()
	}
	items := make([]string, v.Len())
	for i := range items {
		items[i], err = e.value(v.Index(i), fmt.Sprintf("%s[%d]", path, i), v.Type().Elem().Kind() == reflect.Interface)
		if err != nil {
			return "", err
		}
	}
	return tagged(name, "["+strings.Join(items, ",")+"]"), nil
}

func (e encoder) dict(v reflect.Value, path string, boxed bool) (string, error) {
	if v.IsNil() {
		return e.none(v, path, boxed)
	}
	name, err := e.typeName(v.Type(), path)
	if err != nil {
		return "", err
	}
	leave, err := e.enter(v.Pointer(), path)
	if err != nil {
		return "", err
	}
	defer leave()
	pairs := make([]string, 0, v.Len())
	byName := true
	for entries := v.MapRange(); entries.Next(); {
		key, err := e.value(entries.Key(), path+" key", v.Type().Key().Kind() == reflect.Interface)
		if err != nil {
			return "", err
		}
		item, err := e.value(entries.Value(), path+"["+key+"]", v.Type().Elem().Kind() == reflect.Interface)
		if err != nil {
			return "", err
		}
		byName = byName && strings.HasPrefix(key, `"`)
		pairs = append(pairs, key+"\x00"+item)
	}
	sort.Strings(pairs)
	return tagged(name, object(pairs, byName)), nil
}

// object is a JSON object when every key is a string, tagged when it has one key and so could
// be taken for a tag, and a list of pairs otherwise.
func object(pairs []string, byName bool) string {
	for i, pair := range pairs {
		key, item, _ := strings.Cut(pair, "\x00")
		if byName {
			pairs[i] = key + ":" + item
		} else {
			pairs[i] = "[" + key + "," + item + "]"
		}
	}
	inner := strings.Join(pairs, ",")
	switch {
	case !byName:
		return `{"dict":[` + inner + "]}"
	case len(pairs) == 1:
		return `{"dict":{` + inner + "}}"
	}
	return "{" + inner + "}"
}

// none is a nil slice, map, or pointer, which an interface keeps the type of.
func (e encoder) none(v reflect.Value, path string, boxed bool) (string, error) {
	if boxed {
		return "", unsupportedError{path, "is a nil " + v.Type().String() + " in an interface"}
	}
	return "null", nil
}

func (e encoder) pointer(v reflect.Value, path string, boxed bool) (string, error) {
	if v.IsNil() {
		return e.none(v, path, boxed)
	}
	leave, err := e.enter(v.Pointer(), path)
	if err != nil {
		return "", err
	}
	defer leave()
	inner := v.Elem()
	switch {
	case inner.Kind() == reflect.Struct && inner.Type() != timeType:
		return e.fields(inner, "&", path)
	case inner.Kind() == reflect.Pointer || inner.Kind() == reflect.Interface:
		return "", unsupportedError{path, "is a " + v.Type().String()}
	}
	name, err := e.typeName(inner.Type(), path)
	if err != nil {
		return "", err
	}
	text, err := e.value(inner, path, false)
	return tagged("ptr "+name, text), err
}

func (e encoder) fields(v reflect.Value, prefix, path string) (string, error) {
	name, err := e.typeName(v.Type(), path)
	if err != nil {
		return "", err
	}
	if v.Type() == timeType {
		if !v.CanInterface() {
			return "", unsupportedError{path, "is a time in an unexported field"}
		}
		return tagged(name, string(quoted(v.Interface().(time.Time).UTC().Format(time.RFC3339Nano)))), nil
	}
	parts := make([]string, v.NumField())
	for i := range parts {
		field := v.Type().Field(i)
		if !field.IsExported() && field.PkgPath != e.pkg {
			return "", unsupportedError{path, "is a " + v.Type().String() + " with the unexported field " + field.Name}
		}
		item, err := e.value(v.Field(i), path+"."+field.Name, field.Type.Kind() == reflect.Interface)
		if err != nil {
			return "", err
		}
		if inner := v.Field(i); zeroInInterface(inner) && !strings.HasPrefix(item, "{") {
			item = tagged(inner.Elem().Type().Name(), item)
		}
		parts[i] = string(quoted(field.Name)) + ":" + item
	}
	return "{" + string(quoted("go:"+prefix+name)) + ":{" + strings.Join(parts, ",") + "}}", nil
}

// zeroInInterface reports a zero such as any(0). Its type is recorded so that xpt does not
// leave the field out of the literal the way it leaves out a field with its zero value.
func zeroInInterface(v reflect.Value) bool {
	return v.Kind() == reflect.Interface && !v.IsNil() && v.Elem().IsZero()
}

// typeName is t as Go source, with each type from another package written as
// <import/path name>.Type so that xpt can use the name the test file imports it by.
func (e encoder) typeName(t reflect.Type, path string) (string, error) {
	if t.Name() != "" {
		switch {
		case strings.Contains(t.Name(), "["):
			return "", unsupportedError{path, "is a generic " + t.String()}
		case t.PkgPath() == "" || t.PkgPath() == e.pkg:
			return t.Name(), nil
		case !token.IsExported(t.Name()):
			return "", unsupportedError{path, "is a " + t.String() + ", which another package keeps private"}
		}
		name, _, _ := strings.Cut(t.String(), ".")
		return "<" + t.PkgPath() + " " + name + ">." + t.Name(), nil
	}
	prefix := ""
	switch t.Kind() {
	case reflect.Slice:
		prefix = "[]"
	case reflect.Array:
		prefix = "[" + strconv.Itoa(t.Len()) + "]"
	case reflect.Pointer:
		prefix = "*"
	case reflect.Map:
		key, err := e.typeName(t.Key(), path)
		if err != nil {
			return "", err
		}
		prefix = "map[" + key + "]"
	case reflect.Interface:
		if t.NumMethod() == 0 {
			return "any", nil
		}
		return "", unsupportedError{path, "is a " + t.String()}
	default:
		return "", unsupportedError{path, "is a " + t.String()}
	}
	inner, err := e.typeName(t.Elem(), path)
	return prefix + inner, err
}

func (e encoder) enter(pointer uintptr, path string) (func(), error) {
	if e.active[pointer] {
		return nil, unsupportedError{path, "contains itself"}
	}
	e.active[pointer] = true
	return func() { delete(e.active, pointer) }, nil
}

func tagged(name, value string) string {
	return "{" + string(quoted("go:"+name)) + `:{"":` + value + "}}"
}

func quoted(text string) json.RawMessage {
	var out strings.Builder
	encoder := json.NewEncoder(&out)
	encoder.SetEscapeHTML(false)
	if err := encoder.Encode(text); err != nil {
		panic(err)
	}
	return json.RawMessage(strings.TrimSuffix(out.String(), "\n"))
}

// float keeps a decimal point or exponent, so a whole number still reads back as a float.
func float(f float64, bits int) string {
	switch {
	case math.IsNaN(f):
		return `{"float":"nan"}`
	case math.IsInf(f, 0):
		return `{"float":"` + strings.TrimPrefix(strings.ToLower(strconv.FormatFloat(f, 'g', -1, bits)), "+") + `"}`
	}
	text := strconv.FormatFloat(f, 'g', -1, bits)
	if !strings.ContainsAny(text, ".e") {
		text += ".0"
	}
	return text
}
