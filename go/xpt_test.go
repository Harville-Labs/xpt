package xpt

import (
	"strings"
	"testing"
	"time"
)

type color int

type inner struct {
	Name string
	tags []string
}

type outer struct {
	Items map[string]*inner
	Any   any
	When  time.Time
	Limit *int64
	Ratio float64
}

func encoded(t *testing.T, value any) string {
	t.Helper()
	text, err := encode(value, "github.com/Harville-Labs/xpt/go")
	if err != nil {
		t.Fatal(err)
	}
	return string(text)
}

func TestEveryLiteralNamesTheTypeItNeeds(t *testing.T) {
	value := outer{
		Items: map[string]*inner{"b": {Name: "x<y", tags: []string{"t"}}, "a": nil},
		Any:   color(3),
		When:  time.Date(2000, 1, 2, 3, 4, 5, 0, time.FixedZone("", 3600)),
		Limit: Ptr(int64(7)),
		Ratio: 2,
	}
	want := `{"go:outer":{"Items":{"go:map[string]*inner":{"":{"a":null,` +
		`"b":{"go:&inner":{"Name":"x<y","tags":{"go:[]string":{"":["t"]}}}}}}},` +
		`"Any":{"go:color":{"":3}},"When":{"go:<time time>.Time":{"":"2000-01-02T02:04:05Z"}},` +
		`"Limit":{"go:ptr int64":{"":7}},"Ratio":2.0}}`
	if got := encoded(t, value); got != want {
		t.Errorf("\n got %s\nwant %s", got, want)
	}
}

func TestNilAndEmptySlicesDiffer(t *testing.T) {
	type holder struct{ Items []int }
	if encoded(t, holder{}) == encoded(t, holder{Items: []int{}}) {
		t.Error("a nil slice encodes as an empty one")
	}
}

func TestValuesThatHaveNoLiteralAreRefusedByPath(t *testing.T) {
	loop := map[string]any{}
	loop["self"] = loop
	cases := map[string]any{
		`value["self"] contains itself`:           loop,
		"value[1] is a func()":                    []any{1, func() {}},
		"with the unexported field":               []any{&strings.Builder{}},
		"is a string that is not UTF-8":           "\xff",
		"value[0] is a nil []int in an interface": []any{[]int(nil)},
	}
	for want, value := range cases {
		_, err := encode(value, "p")
		if err == nil || !strings.Contains(err.Error(), want) {
			t.Errorf("got %v, want an error with %q", err, want)
		}
	}
}

func TestEqualValuesPass(t *testing.T) {
	Expect(t, map[string]int{"a": 1, "b": 2}, map[string]int{"b": 2, "a": 1})
	Expect(t, []float64{1}, []float64{1.0})
}

func TestStoredNumbersCompareByValueAndKind(t *testing.T) {
	for _, c := range []struct {
		a, b string
		want bool
	}{
		{"9007199254740993", "9007199254740992", false},
		{"1e+21", "1e21", true},
		{"1", "1.0", false},
		{`{"a":[1,2.50],"b":null}`, `{"b":null,"a":[1,2.5]}`, true},
	} {
		if got := same([]byte(c.a), []byte(c.b)); got != c.want {
			t.Errorf("same(%s, %s) = %v", c.a, c.b, got)
		}
	}
}

func TestPackageOfAFunctionName(t *testing.T) {
	if got := packageOf("example.com/a%2eb.(*Cart).Total.func1"); got != "example.com/a.b" {
		t.Error(got)
	}
}
