# prettier__prettier-5657


HTML Angular parser removes necessary parentheses causing early block closing
**Prettier 1.15.3**
[Playground link](https://prettier.io/playground/#N4Igxg9gdgLgprEAuEAeADgPgDpQAQF7DC6Fl4DkAJnADZzwWnksA+eMATgIZQDOtbvCREA7gAshIgBQUEMAJaK4fCnnZdeAoXBHBIAV1gjunHgE8AdPSgBzGOIC+ASkfMCjt1FQB6LCAAaEAh0RWg+ZFBTTghRAAVTBAiUbgA3CAUqQJAAIx4wAGsGAGV0bjAFO2QAM25aPjgg8RgAW1oAdXElFTKwOGKkpQVUpXNkcD4IoMqGzhg4nlsW7hq6hqCAKz4ADwAhfKKYYu4WuAAZSrhV+saQLe3iytt6AEUDCHhr9ZAyzlnx3i2AyCTjZdCcSowdqZBzIAAcAAYguCIA12jx0ONwSo4JxUlcgpw4ABHAwKIkLbhLFZIWo3IINFoKZBcAy3PhPV7vT60ta3GDcHLQqiwpAAJiCmgUtCeAGEIC1luMoNACSADA0ACqC5J0hqeIA)
```sh
--no-bracket-spacing
--parser angular
```

**Input:**
```html
<p>
    {{
        'delete'
            | translate: {what: ('entities' | translate: {count: array.length})}
    }}
</p>
```

**Output:**
```html
<p>
  {{
    "delete" | translate: {what: "entities" | translate: {count: array.length}}
  }}
</p>

```

**Expected behavior:**
The parentheses should be kept to prevent angular from parsing the two closing curly brackets as the end of the block
